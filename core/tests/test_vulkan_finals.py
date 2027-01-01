"""Opt-in real Mesa software compute and independent linear EXR checks."""
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import signal
import struct
import subprocess
import time
import unittest
import zlib

import test_project_finals as project_finals
from test_blend_finals import BIN, read_exr

def exr_bytes_without_job(path):
    # Full bytes except the fingerprint (which intentionally changes with
    # loaded module bytes even if every scanline is identical).
    _, _, _, tags = read_exr(path)
    kind, job = tags['bfJob']
    assert kind == 'string' and len(job) == 64
    prefix = b'bfJob\0string\0' + struct.pack('<I', len(job))
    return path.read_bytes().replace(prefix + job, prefix + bytes(len(job)), 1)


@unittest.skipUnless(os.getenv('BLOODFORGE_TEST_VULKAN_ICD'), 'opt in with a Mesa ICD manifest')
class VulkanFinals(unittest.TestCase):
    def setUp(self):
        project_finals.ProjectFinals.setUp(self)
        self.args += ['--end', '.125']
        self.env = {'PATH': '/nonexistent', 'VK_ICD_FILENAMES': os.environ['BLOODFORGE_TEST_VULKAN_ICD']}
        for key in ('VK_INSTANCE_LAYERS', 'VK_LAYER_PATH', 'LD_LIBRARY_PATH'):
            if key in os.environ:
                self.env[key] = os.environ[key]

    def run_cli(self, *flags, backend='vulkan-software', code=0, binary=BIN, env=None, trace=None):
        cmd = [binary, *self.args[1:], '--backend', backend, *flags]
        if trace is not None:
            cmd = [shutil.which('strace'), '-f', '-e', 'trace=%file', '-o', trace, *cmd]
        p = subprocess.run(cmd, cwd=self.root,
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
        self.assert_sequence_real_kill_and_resume()

    @unittest.skipUnless(hasattr(signal, 'SIGSTOP') and hasattr(os, 'WUNTRACED'), 'needs POSIX job control')
    def test_disk_sequence_real_kill_and_resume(self):
        self.disk_fixture()
        del self.args[-2:]
        self.project['tracks'] = [dict(node='Rig', path='translation', frames=[0, 7],
                                       values=[[3, 0, -2], [-2, 2, -1]]),
                                  dict(node='Lamp', path='light.intensity', frames=[0, 7], values=[32, 64])]
        self.scene.write_text(json.dumps(self.project))
        self.assert_sequence_real_kill_and_resume()

    @unittest.skipUnless(hasattr(signal, 'SIGSTOP') and hasattr(os, 'WUNTRACED'), 'needs POSIX job control')
    def test_textured_mixed_sequence_real_kill_and_resume(self):
        self.sequence_fixture(point=True)
        self.write_texture_tile()
        self.project['textures'] = {'ink': 'ink.png'}
        self.project['materials']['red']['texture'] = 'ink'
        next(n for n in self.project['nodes'] if n['name'] == 'Bar')['uv_axes'] = 'xy'
        self.project['nodes'].append(dict(name='Sun', light=dict(type='directional', intensity=5)))
        self.scene.write_text(json.dumps(self.project))
        self.assert_sequence_real_kill_and_resume()

    def assert_sequence_real_kill_and_resume(self):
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
    def test_sequence_exr_row_and_checkpoint_hashes(self):
        self.sequence_fixture(point=True)
        p = self.run_cli('--time', '.25', '-o', self.out)
        b3sum = os.getenv('BLOODFORGE_TEST_B3SUM') or shutil.which('b3sum')
        def digest(data):
            return subprocess.run([b3sum], input=data, capture_output=True, check=True).stdout.split()[0]
        record = (self.out / 'job.txt').read_bytes()
        fields = dict(line.split('=', 1) for line in record.decode().splitlines())
        self.assertEqual([fields[k] for k in ('fps', 'first', 'frames')], ['8', '2', '6'])
        module = Path(BIN).resolve().with_name('bloodforge-vulkan-finals-v1.so')
        policy, code_hash, runtime = fields['renderer'].split(':')
        self.assertEqual(policy, 'vulkan-software-stage-solid-1')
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

        # A different recorded runtime cannot reuse even an intact prefix.
        record_path = self.out / 'job.txt'
        record_path.write_bytes(record.replace(runtime.encode(), b'0'*64))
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

    def directional_fixture(self):
        # Looking down -Z at the front of the white box (z=-4). The light's
        # incident vectors are (+/-.6, 0, .8), independent of its position.
        self.geom.write_text('box Wall 12 12 .2\nmove Wall 0 0 -4.1\n')
        self.project['nodes'] = [dict(name='A', camera=dict(yfov_degrees=90, zfar=20)),
                                 dict(name='Rig', translation=[-4, 2, -1]),
                                 dict(name='Sun', parent='Rig', light=dict(type='directional')),
                                 dict(name='Wall', material='receiver')]
        self.project['materials'] = dict(receiver=dict(base_color=[1, 1, 1, 1], roughness=1),
                                         absorber=dict(base_color=[0, 0, 0, 1], metallic=1, roughness=1))
        self.project['finals_look'] = {'environment_strength': 0}
        self.project['shots'] = [dict(id='one', camera='A', start=0, end=8)]
        del self.project['events']
        s, c = math.sqrt(.1), math.sqrt(.9)
        self.project['tracks'] = [dict(node=node, path=path, interpolation='STEP', frames=frames, values=values)
                                  for node, path, frames, values in [
                                      ('Rig', 'rotation', [0, 1, 2], [[0, 0, 0, 1], [0, s, 0, c], [0, -s, 0, c]]),
                                      ('Sun', 'light.intensity', [0, 1, 3], [0, 12, 24]),
                                      ('Sun', 'light.color', [0, 1, 3], [[1, 1, 1], [1, .5, .25], [.25, .5, 1]])]]
        self.args[-2:] = ['--time', '.125', '--end', '.5']
        self.scene.write_text(json.dumps(self.project))

    def test_directional_hdr_parent_motion_and_unbounded_shadow(self):
        self.directional_fixture()
        names = [f'frame-{i:06}.exr' for i in range(3)]
        open_job = self.root / 'open'
        p = self.run_cli('-o', open_job)
        self.assertIn('device=llvmpipe', p.stderr)
        self.assertEqual(len(re.findall(r'completed compute/fence/readback .*shadows=[1-9][0-9]*', p.stderr)), 3)
        self.assertIn('renderer=vulkan-software-stage-directional-1:', (open_job / 'job.txt').read_text())

        def witness(job, i):
            w, h, pixels, tags = read_exr(job / names[i])
            self.assertEqual((w, h), (64, 64))
            self.assertEqual(tags['bfSavedFrame'], ('int', struct.pack('<i', i+1)))
            self.assertEqual(tags['bfClipIndex'], ('int', struct.pack('<i', i)))
            return pixels[32*w+32]

        # Independent roughness=1 GGX + Lambert witness. Over the entire
        # center pixel cone, nv >= 1/sqrt(1+2/32^2), and Schlick F is
        # within 1e-6 of .04 for these wi. Use on-axis wo and a bound that
        # covers every possible jitter; no CPU render or shader RNG needed.
        nl, nv, fresnel = .8, 1, .04
        brdf_cos = nl*((1-fresnel) + fresnel/((1+nl)*(1+nv)))/math.pi
        expected = [(12, 6, 3), (12, 6, 3), (6, 12, 24)]
        cpu = self.root / 'cpu'
        self.run_cli('-o', cpu, backend='cpu')
        for i, power in enumerate(expected):
            rgb = witness(open_job, i)
            self.assertGreater(max(rgb), 1)
            for value, reference, channel_power in zip(rgb, witness(cpu, i), power):
                self.assertAlmostEqual(value, brdf_cos*channel_power, delta=2e-4)
                self.assertAlmostEqual(value, reference, delta=2e-5)

        # The positive incident ray reaches x=1.5 at z=-2 and x=75 at
        # z=96, well beyond the authored lamp position and behind camera.
        # Neither blocker intersects the primary pixel or the negative ray.
        wall = self.geom.read_text()
        self.project['nodes'].append(dict(name='Block', material='absorber'))
        self.scene.write_text(json.dumps(self.project))
        for x, z, extent in [(1.5, -2, 1), (75, 96, 2)]:
            self.geom.write_text(wall+f'box Block {extent} {extent} .2\nmove Block {x} 0 {z}\n')
            job = self.root / f'block-{z}'
            self.run_cli('-o', job)
            self.assertEqual(witness(job, 0), (0, 0, 0), z)
            for i in [1, 2]:
                # A secondary bounce can contribute a tiny amount when the
                # nearby blocker is not in the primary point's shadow ray.
                for actual, ref in zip(witness(job, i), witness(open_job, i)):
                    self.assertAlmostEqual(actual, ref, delta=1e-5, msg=str((z, i)))

        missing = job / names[1]
        exact = missing.read_bytes()
        missing.unlink()
        keep = self.retained_files(job)
        self.assertIn('job mismatch', self.run_cli('--resume', '-o', job, backend='cpu', code=1).stderr)
        self.assertEqual(keep, self.retained_files(job))
        p = self.run_cli('--resume', '-o', job)
        self.assertEqual(p.stderr.count('completed compute/fence/readback'), 1)
        self.assertEqual(missing.read_bytes(), exact)
        self.assertEqual(keep, {k: v for k, v in self.retained_files(job).items() if k != names[1]})

    @unittest.skipUnless(os.getenv('BLOODFORGE_TEST_VULKAN_PREDIRECTIONAL_CORE'), 'requires a frozen legacy module')
    def test_old_module_explicitly_refuses_project_directional_extension(self):
        self.directional_fixture()
        module = 'bloodforge-vulkan-finals-v1.so'
        exe = self.root / 'bloodforge'
        shutil.copy2(BIN, exe)
        shutil.copyfile(Path(os.environ['BLOODFORGE_TEST_VULKAN_PREDIRECTIONAL_CORE']).with_name(module), self.root / module)
        # Prove the capability check precedes device enumeration.
        dead = dict(self.env, VK_ICD_FILENAMES=str(self.root / 'no-icd.json'))
        for flags in [('-o', self.out), ('--probe',)]:
            p = self.run_cli(*flags, binary=exe, env=dead, code=1)
            self.assertIn('adjacent module does not support project directional lights', p.stderr)
            self.assertNotIn('vkCreateInstance', p.stderr)
            self.assertFalse(self.out.exists())

    @unittest.skipUnless(os.getenv('BLOODFORGE_TEST_VULKAN_FAULT_SO'), 'requires preload fault shim')
    def test_directional_late_fence_failure_and_resume(self):
        self.directional_fixture()
        full = self.root / 'full'
        p = self.run_cli('-o', full)
        tiles = int(re.search(r'completed compute/fence/readback tiles=(\d+)', p.stderr)[1])
        wait = str(tiles+2)
        for fault in ('timeout', 'lost'):
            with self.subTest(fault=fault):
                out = self.root / fault
                env = dict(self.env, LD_PRELOAD=os.environ['BLOODFORGE_TEST_VULKAN_FAULT_SO'],
                           BF_TEST_VKF_FAULT=fault, BF_TEST_VKF_WAIT_AT=wait)
                p = self.run_cli('-o', out, env=env, code=1)
                self.assertIn(f'injected {fault} after real fence {wait}', p.stderr)
                self.assertEqual(p.stderr.count('completed compute/fence/readback'), 1)
                keep = self.retained_files(out)
                self.assertEqual(set(keep), {'job.txt', 'frame-000000.exr'})
                self.assertEqual({p.name for p in out.iterdir()}, set(keep)|{'.job.txt.lock'})
                p = self.run_cli('--resume', '-o', out)
                self.assertEqual(p.stderr.count('completed compute/fence/readback'), 2)
                after = self.retained_files(out)
                self.assertEqual(keep, {name: after[name] for name in keep})
                self.assertEqual(set(after), set(self.retained_files(full)))
                for name in after:
                    self.assertEqual((out / name).read_bytes(), (full / name).read_bytes())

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

    def disk_fixture(self):
        self.project['nodes'] = [dict(name='A', camera=dict(yfov_degrees=90)),
                                 dict(name='Rig', translation=[3, 0, -2]),
                                 dict(name='Lamp', parent='Rig', light=dict(type='point', intensity=128,
                                                                            color=[1, .5, .25])),
                                 dict(name='Wall', material='receiver')]
        self.project['materials'] = dict(receiver=dict(base_color=[1, 1, 1, 1], roughness=1),
                                         absorber=dict(base_color=[0, 0, 0, 1], metallic=1, roughness=1))
        self.project['finals_look'] = dict(environment_strength=0, disk_radius=1.2)
        self.project['shots'] = [dict(id='one', camera='A', start=0, end=8)]
        self.project['tracks'] = []
        del self.project['events']
        self.scene.write_text(json.dumps(self.project))
        self.geom.write_text('box Wall 12 12 .5\nmove Wall 0 0 -4.25\n')

    def test_disk_hdr_finite_occlusion_and_sampled_penumbra(self):
        self.assert_disk_hdr_finite_occlusion(False)

    def test_textured_disk_hdr_finite_occlusion_and_sampled_penumbra(self):
        self.assert_disk_hdr_finite_occlusion(True)

    def add_disk_texture(self):
        _, texels = self.write_texture_tile()
        (self.root / 'unused.png').write_bytes(self.texture_png(1, 1, [bytes([0, 0, 0])]))
        self.project['textures'] = {'ink': 'ink.png', 'first': 'unused.png'}
        self.project['nodes'][3]['uv_axes'] = 'xy'
        self.project['materials']['receiver'].update(base_color=[.8, .61, .37, 1], texture='ink')
        self.scene.write_text(json.dumps(self.project))
        return texels

    def add_disk_sun(self):
        angle = math.asin(.6)
        sun = dict(name='Sun', rotation=[0, math.sin(angle/2), 0, math.cos(angle/2)],
                   light=dict(type='directional', intensity=64, color=[.25, .5, 1]))
        self.project['nodes'].append(sun)
        self.scene.write_text(json.dumps(self.project))
        return sun

    def test_disk_directional_uses_independent_shadow_segments(self):
        for textured in (False, True):
            with self.subTest(textured=textured):
                self.setUp()
                self.disk_fixture()
                if textured:
                    self.add_disk_texture()
                sun = self.add_disk_sun()
                self.args[self.args.index('--spp') + 1] = '1'  # same jitter across single-light controls
                wall = self.geom.read_text()
                nodes = self.project['nodes'][:]
                x, y = 32, 32

                def render(name, omit=None, block=None, backend='vulkan-software', reverse=False):
                    selected = [n for n in nodes if n['name'] != omit]
                    if reverse:
                        selected = [sun, *selected[:-1]]
                    if block:
                        selected.append(dict(name='Block', material='absorber'))
                    self.project['nodes'] = selected
                    self.project['finals_look']['disk_radius'] = 0 if omit == 'Lamp' else 1.2
                    self.scene.write_text(json.dumps(self.project))
                    self.geom.write_text(wall + (f'box Block {block[0]} {block[0]} .001\n'
                                                 f'move Block {block[1]} 0 {block[2]}\n' if block else ''))
                    job = self.root / name
                    p = self.run_cli('-o', job, backend=backend)
                    w, h, rgb, _ = read_exr(job / 'frame-000000.exr')
                    self.assertEqual((w, h), (64, 64))
                    return rgb[y*w+x], p

                def close(actual, target):
                    for got, want in zip(actual, target):
                        self.assertAlmostEqual(got, want, delta=6e-5, msg=(actual, target))

                disk, _ = render('disk-only', omit='Sun')
                directional, _ = render('sun-only', omit='Lamp')
                both, p = render('both')
                self.assertIn('vulkan-software (CPU device) device=llvmpipe', p.stderr)
                self.assertIn('vulkan-software-stage-disk-directional' + ('-texture' if textured else '') + '-1',
                              p.stderr)
                self.assertRegex(p.stderr, r'completed compute/fence/readback .*shadows=8192')
                self.assertGreater(max(both), 1)
                close(both, [a+b for a, b in zip(disk, directional)])
                close(both, render('cpu', backend='cpu')[0])
                close(both, render('sun-first', reverse=True)[0])
                # At this receiver, disk rays cross z=-2.2 around x=2.7;
                # the sun ray instead crosses at x~1.4, left of the blocker.
                close(render('disk-stop', block=(2.3, 2.7, -2.2))[0], directional)
                close(render('beyond-disk', block=(1.6, 4.5, -1))[0], both)
                # The caster is farther than the camera far distance (100),
                # but in the unbounded directional ray, never a disk ray.
                close(render('sun-stop', block=(2, 150, 196))[0], disk)

    @unittest.skipUnless(hasattr(signal, 'SIGSTOP') and hasattr(os, 'WUNTRACED'), 'needs POSIX job control')
    def test_textured_disk_directional_real_kill_and_resume(self):
        self.disk_fixture()
        self.add_disk_texture()
        self.add_disk_sun()
        del self.args[-2:]
        self.project['tracks'] = [dict(node='Rig', path='translation', frames=[0, 7],
                                       values=[[3, 0, -2], [-2, 2, -1]]),
                                  dict(node='Sun', path='light.intensity', frames=[0, 7], values=[32, 64])]
        self.scene.write_text(json.dumps(self.project))
        self.assert_sequence_real_kill_and_resume()

    def test_disk_directional_does_not_admit_authored_range(self):
        self.disk_fixture()
        sun = self.add_disk_sun()
        lamp = self.project['nodes'][2]
        dead = dict(self.env, VK_ICD_FILENAMES=str(self.root / 'no-icd.json'))
        for node in (lamp, sun):
            with self.subTest(node=node['name']):
                node['light']['range'] = 2
                self.scene.write_text(json.dumps(self.project))
                for backend in ('cpu', 'vulkan-software'):
                    p = self.run_cli('-o', self.out, backend=backend, env=dead, code=1)
                    self.assertIn('finite light range not supported' if node is lamp else 'Sun: invalid light range',
                                  p.stderr)
                    self.assertNotIn('Vulkan initialization failed', p.stderr)
                    self.assertFalse(self.out.exists())
                del node['light']['range']

    def test_textured_disk_indirect_and_resume_identity(self):
        self.disk_fixture()
        self.add_disk_texture()
        direct = self.root / 'direct'
        self.run_cli('-o', direct)
        self.project['finals_look']['environment_strength'] = 4
        self.scene.write_text(json.dumps(self.project))
        host = self.root / 'cpu'
        self.run_cli('-o', host, backend='cpu')
        indirect = self.root / 'indirect'
        p = self.run_cli('-o', indirect)
        self.assertRegex(p.stderr, r'escapes=[1-9][0-9]* shadows=[1-9][0-9]*')
        name = 'frame-000000.exr'
        a, b = [read_exr(d / name)[2] for d in (host, indirect)]
        direct_rgb = read_exr(direct / name)[2]
        for x, y in [(9, 11), (22, 39), (31, 31), (53, 52)]:
            self.assertGreater(max(b[y*64+x]), max(direct_rgb[y*64+x]) + .1)
            for want, got in zip(a[y*64+x], b[y*64+x]):
                self.assertAlmostEqual(got, want, delta=2e-4, msg=(x, y))
        self.assertGreater(max(max(rgb) for rgb in b), 1)
        self.assert_texture_resume_identity(self.root / 'ink.png')

    def assert_disk_hdr_finite_occlusion(self, textured):
        self.disk_fixture()
        texels = self.add_disk_texture() if textured else None
        intensity = 2048 if textured else 128  # retain HDR after the tint and texture
        spp_at = self.args.index('--spp') + 1
        wall = self.geom.read_text()
        # Left-to-right: fully lit, transition, umbra. All receiver camera
        # rays miss the blocker (which lies to the right of these rays).
        rois = [range(4, 9), range(19, 24), range(29, 34)]
        points = [(x, y) for roi in rois for y in range(28, 36) for x in roi]
        color = (1, .5, .25)
        cases = dict(open=None, blocked=(1.5, -3), beyond=(4.5, -1), tilted=None, reversed=None, off=None)
        angle = math.pi/9
        tilt = [0, math.sin(angle/2), 0, math.cos(angle/2)]

        def hash32(n):
            n = ((n ^ (n >> 16)) * 0x7feb352d) & 0xffffffff
            n = ((n ^ (n >> 15)) * 0x846ca68b) & 0xffffffff
            return n ^ (n >> 16)

        def unit(v):
            length = math.sqrt(sum(a*a for a in v))
            return [a / length for a in v]

        def surface(sx, sy):
            if texels is None:
                return [1, 1, 1]
            def linear(byte):
                v = byte/255
                return v/12.92 if v <= .04045 else ((v+.055)/1.055)**2.4
            tx, ty = (.5+sx/3)*3-.5, (.5-sy/3)*2-.5
            ix, iy = math.floor(tx), math.floor(ty)
            fx, fy = tx-ix, ty-iy
            return [tint*sum(a*b*linear(texels[((iy+dy)%2)*3+(ix+dx)%3][c])
                             for dx, a in enumerate((1-fx, fx)) for dy, b in enumerate((1-fy, fy)))
                    for c, tint in enumerate((.8, .61, .37))]

        def expected(x, y, block, tilted):
            # Independent one-sample camera/plane and finite box intersection.
            # The environment is off, and the fixed witness rays have no
            # second-bounce contribution from the thin occluder.
            rng = hash32(y*64+x)
            jx, jy, u, v = [(hash32((rng+i*0x9e3779b9) & 0xffffffff) >> 8)/2**24
                            for i in range(1, 5)]
            sx, sy = 2*(x+jx)/64-1, 1-2*(y+jy)/64
            origin = (4*sx, 4*sy, -4+1e-5)
            r, az = 1.2*math.sqrt(u), 2*math.pi*v
            rx, ry = r*math.cos(az), r*math.sin(az)
            sin_t, cos_t = (math.sin(angle), math.cos(angle)) if tilted else (0, 1)
            source = (3+rx*cos_t, ry, -2-rx*sin_t)
            delta = [a-b for a, b in zip(source, origin)]
            if block is not None:
                lo, hi = 0, 1
                for o, d, c, extent in zip(origin, delta, (block[0], 0, block[1]), (.8, .8, .0005)):
                    a, b = sorted(((c-extent-o)/d, (c+extent-o)/d))
                    lo, hi = max(lo, a), min(hi, b)
                if lo < hi:
                    return [0, 0, 0]
            wo, wi = unit((-sx, -sy, 1)), unit(delta)
            half = unit([a+b for a, b in zip(wo, wi)])
            f = .04 + .96*(1-sum(a*b for a, b in zip(wo, half)))**5
            # Dielectric, roughness 1, D=1/pi; area cancels with
            # normalized emitted power. Distinct emitter/receiver cosines.
            cos_light = max(0, wi[0]*sin_t + wi[2]*cos_t)
            scale = intensity*wi[2]*cos_light / (math.pi*sum(d*d for d in delta))
            return [c * scale * (base*(1-f) + f/((1+wo[2])*(1+wi[2])))
                    for base, c in zip(surface(sx, sy), color)]

        results = {}
        for spp in (1, 64):
            self.args[spp_at] = str(spp)
            for name, block in cases.items():
                self.project['nodes'] = self.project['nodes'][:4]
                lamp = self.project['nodes'][2]
                lamp['rotation'] = {'tilted': tilt, 'reversed': [0, 1, 0, 0]}.get(name, [0, 0, 0, 1])
                lamp['light']['intensity'] = 0 if name == 'off' else intensity
                if block:
                    self.project['nodes'].append(dict(name='Block', material='absorber'))
                self.scene.write_text(json.dumps(self.project))
                self.geom.write_text(wall + (f'box Block 1.6 1.6 .001\nmove Block {block[0]} 0 {block[1]}\n'
                                             if block else ''))
                for backend in ('cpu', 'vulkan-software'):
                    out = self.root / f'{name}-{spp}-{backend}'
                    p = self.run_cli('-o', out, backend=backend)
                    if backend == 'vulkan-software':
                        self.assertIn('vulkan-software (CPU device) device=llvmpipe', p.stderr)
                        self.assertIn('vulkan-software-stage-disk' + ('-texture' if textured else '') + '-1', p.stderr)
                        if name == 'open':
                            self.assertRegex(p.stderr, r'completed compute/fence/readback .*shadows=[1-9][0-9]*')
                    w, h, pixels, _ = read_exr(out / 'frame-000000.exr')
                    self.assertEqual((w, h), (64, 64))
                    rgb = [pixels[y*w+x] for x, y in points]
                    results[spp, name, backend] = rgb
                    if spp == 1:
                        for (x, y), actual in zip(points, rgb):
                            target = [0, 0, 0] if name in ('off', 'reversed') else expected(x, y, block, name == 'tilted')
                            for a, c in zip(actual, target):
                                self.assertAlmostEqual(a, c, delta=4e-5, msg=(name, backend, x, y))
                cpu, vk = [results[spp, name, b] for b in ('cpu', 'vulkan-software')]
                error = max(abs(a-b) for c, k in zip(cpu, vk) for a, b in zip(c, k))
                self.assertLessEqual(error, 4e-5, (spp, name, error))
        for backend in ('cpu', 'vulkan-software'):
            open_rgb, blocked_rgb = [results[64, name, backend] for name in ('open', 'blocked')]
            ratios = []
            for roi in rois:
                indices = [i for i, (x, _) in enumerate(points) if x in roi]
                ratios.append(sum(blocked_rgb[i][0] for i in indices)/sum(open_rgb[i][0] for i in indices))
            self.assertGreater(max(p[0] for p in open_rgb), 1)
            self.assertGreater(ratios[0], .99, ratios)
            self.assertTrue(.15 < ratios[1] < .85, ratios)
            self.assertLess(ratios[2], .01, ratios)

    @unittest.skipUnless(os.getenv('BLOODFORGE_TEST_VULKAN_FAULT_SO'), 'requires Vulkan fault interposer')
    def test_disk_directional_atlas_capacity_includes_full_light_packet(self):
        self.disk_fixture()
        self.add_disk_texture()
        del self.project['textures']['first']
        (self.root / 'ink.png').write_bytes(self.texture_png(512, 512, [bytes([90, 130, 240]*512)]*512))
        self.add_disk_sun()
        env = dict(self.env, LD_PRELOAD=os.environ['BLOODFORGE_TEST_VULKAN_FAULT_SO'])
        short = dict(env, BF_TEST_VKF_FAULT='disk-atlas-range')
        exact = dict(env, BF_TEST_VKF_FAULT='disk-directional-atlas-range')
        before = set(self.root.rglob('*'))
        p = self.run_cli('-o', self.out, env=short, code=1)
        self.assertIn('insufficient storage buffer range', p.stderr)
        self.assertEqual(set(self.root.rglob('*')), before)
        p = self.run_cli('--probe', env=exact)
        self.assertIn('completed compute/fence/readback', p.stderr)
        self.assertEqual(set(self.root.rglob('*')), before)
        self.project['nodes'].pop()
        self.scene.write_text(json.dumps(self.project))
        self.assertIn('completed compute/fence/readback', self.run_cli('--probe', env=short).stderr)

    @staticmethod
    def texture_png(w, h, rows):
        def chunk(tag, data):
            return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', zlib.crc32(tag + data))
        return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>2I5B', w, h, 8, 2, 0, 0, 0))
                + chunk(b'IDAT', zlib.compress(b''.join(b'\0' + row for row in rows))) + chunk(b'IEND', b''))

    def write_texture_tile(self):
        texels = [(220, 38, 94), (80, 245, 42), (62, 126, 205),
                  (148, 110, 15), (17, 185, 248), (239, 60, 115)]
        texture = self.root / 'ink.png'
        texture.write_bytes(self.texture_png(3, 2, [bytes(sum(texels[i:i+3], ())) for i in (0, 3)]))
        return texture, texels

    def texture_fixture(self, point=True):
        texture, texels = self.write_texture_tile()
        self.geom.write_text('box Wall 10 10 .5\nmove Wall 0 0 -4.25\n')
        self.project.update(nodes=[dict(name='A', camera=dict(yfov_degrees=90)),
                                   dict(name='Wall', material='paint', uv_axes='xy')],
                            shots=[dict(id='one', camera='A', start=0, end=8)], tracks=[],
                            textures={'ink': 'ink.png'},
                            materials={'paint': dict(base_color=[.8, .61, .37, 1], texture='ink', roughness=1)},
                            finals_look={'environment_strength': 0 if point else 4})
        if point:
            self.project['nodes'].append(dict(name='Lamp', translation=[0, 0, -2],
                                              light=dict(type='point', intensity=256)))
        self.scene.write_text(json.dumps(self.project))
        return texture, texels

    def directional_texture_fixture(self):
        self.directional_fixture()
        # Reuse the asymmetric PNG triangle-corner UV fixture without moving
        # the receiver or camera as the incident direction changes.
        path, texels = self.write_texture_tile()
        self.project['textures'] = {'ink': 'ink.png'}
        self.geom.write_text('box Wall 10 10 .5\nmove Wall 0 0 -4.25\n')
        self.project['nodes'][-1]['uv_axes'] = 'xy'
        self.project['materials']['receiver'].update(base_color=[.8, .61, .37, 1], texture='ink')
        self.scene.write_text(json.dumps(self.project))
        return path, texels

    def mixed_fixture(self, textured):
        _, texels = self.directional_texture_fixture()
        self.project['nodes'].append(dict(name='Point', translation=[-2, 0, -2],
                                          light=dict(type='point', intensity=256, color=[.25, .5, 1])))
        if not textured:
            del self.project['textures'], self.project['materials']['receiver']['texture']
            del self.project['nodes'][3]['uv_axes']
        self.scene.write_text(json.dumps(self.project))
        return texels

    def test_mixed_hdr_additivity_and_independent_shadow_segments(self):
        for textured in (False, True):
            with self.subTest(textured=textured):
                self.setUp()
                texels = self.mixed_fixture(textured)
                full = self.project['nodes'][:]
                open_wall = self.geom.read_text()
                x, y = 32, 32

                def render(name, nodes, blocker=None, backend='vulkan-software'):
                    self.project['nodes'] = nodes + ([dict(name='Block', material='absorber')] if blocker else [])
                    # Controls that omit the Sun must also omit its radiance tracks.
                    tracks = self.project['tracks']
                    self.scene.write_text(json.dumps(dict(self.project, tracks=[
                        t for t in tracks if any(n['name'] == t['node'] for n in nodes)])))
                    self.geom.write_text(open_wall + (f'box Block {blocker[0]} {blocker[0]} .1\n'
                                                      f'move Block {blocker[1]} 0 {blocker[2]}\n' if blocker else ''))
                    job = self.root / name
                    report = self.run_cli('-o', job, backend=backend)
                    w, h, rgb, tags = read_exr(job / 'frame-000000.exr')
                    self.assertEqual((w, h), (64, 64))
                    self.assertEqual(tags['bfSavedFrame'], ('int', struct.pack('<i', 1)))
                    return job, report, rgb[y*w+x]

                def close(actual, target):
                    for got, want in zip(actual, target):
                        self.assertAlmostEqual(got, want, delta=6e-5, msg=(actual, target))

                job, report, both = render('mixed', full)
                self.assertIn('vulkan-software (CPU device) device=llvmpipe', report.stderr)
                self.assertEqual(re.findall(r'completed compute/fence/readback .*shadows=(\d+)', report.stderr),
                                 [str(64*64*4*2)]*3)
                self.assertIn('renderer=vulkan-software-stage-mixed' + ('-texture' if textured else '') + '-1:',
                              (job / 'job.txt').read_text())
                point = render('point', [n for n in full if n['name'] != 'Sun'])[2]
                sun = render('sun', full[:-1])[2]
                # Independent receiver oracle: roughness=1 GGX on z=-4, with
                # primary jitter, linear bilerp and each light's own irradiance.
                def hash32(n):
                    for shift, m in [(16, 0x7feb352d), (15, 0x846ca68b)]:
                        n = ((n ^ (n >> shift))*m) & 0xffffffff
                    return n ^ (n >> 16)

                def unit(v):
                    return [a / math.sqrt(sum(b*b for b in v)) for a in v]

                def linear(byte):
                    v = byte/255
                    return v/12.92 if v <= .04045 else ((v+.055)/1.055)**2.4

                expected = [[0., 0., 0.], [0., 0., 0.]]
                rng = hash32(y*64+x)
                step = 0x9e3779b9
                for _ in range(4):
                    jx, jy = [(hash32((rng+i*step) & 0xffffffff) >> 8)/2**24 for i in (1, 2)]
                    rng = (rng+5*step) & 0xffffffff
                    sx, sy = 2*(x+jx)/64-1, 1-2*(y+jy)/64
                    tx, ty = (.5+.4*sx)*3-.5, (.5-.4*sy)*2-.5
                    ix, iy = math.floor(tx), math.floor(ty)
                    fx, fy = tx-ix, ty-iy
                    delta = [-2-4*sx, -4*sy, 2-1e-5]
                    wo = unit((-sx, -sy, 1))
                    for total, wi, power, falloff in zip(expected, [unit(delta), (.6, 0, .8)],
                                                         [(64, 128, 256), (12, 6, 3)],
                                                         [1/sum(a*a for a in delta), 1]):
                        half = unit([a+b for a, b in zip(wo, wi)])
                        f = .04 + .96*(1-sum(a*b for a, b in zip(wo, half)))**5
                        for c, tint in enumerate((.8, .61, .37)):
                            tex = sum(a*b*linear(texels[((iy+dy)%2)*3+(ix+dx)%3][c])
                                      for dx, a in enumerate((1-fx, fx)) for dy, b in enumerate((1-fy, fy)))
                            total[c] += falloff*power[c]*wi[2]/(4*math.pi)*(
                                tint*(tex if textured else 1)*(1-f)+f/((1+wo[2])*(1+wi[2])))
                close(point, expected[0])
                close(sun, expected[1])
                close(both, tuple(a+b for a, b in zip(*expected)))
                close(both, render('cpu', full, backend='cpu')[2])
                close(both, render('point-first', [full[-1], *full[:-1]])[2])
                self.assertGreater(max(both), 1)
                close(render('point-stop', full, (.4, -1, -3))[2], sun)
                close(render('beyond-point', full, (.9, -4, 0))[2], both)
                close(render('distant-sun-stop', full, (2, 75, 96))[2], point)

                # Rebuild a missing interior frame; no retained artifact is changed.
                missing = job / 'frame-000001.exr'
                exact = missing.read_bytes()
                missing.unlink()
                retained = self.retained_files(job)
                self.geom.write_text(open_wall)
                self.project['nodes'] = full
                self.scene.write_text(json.dumps(self.project))
                self.run_cli('--resume', '-o', job)
                self.assertEqual(missing.read_bytes(), exact)
                after = self.retained_files(job)
                self.assertEqual({k: after[k] for k in retained}, retained)

                # Texture modulation is shared by direct and indirect transport.
                self.project['finals_look']['environment_strength'] = 2
                indirect = render('indirect', [n for n in full if n['name'] not in ('Sun', 'Point')])[2]
                with_env = render('mixed-env', full)[2]
                self.assertGreater(min(indirect), 0)
                close(with_env, [a+b for a, b in zip(both, indirect)])
                close(with_env, render('cpu-env', full, backend='cpu')[2])

    @unittest.skipUnless(os.getenv('BLOODFORGE_TEST_VULKAN_FAULT_SO'), 'requires Vulkan fault interposer')
    def test_mixed_atlas_range_includes_second_light_record(self):
        self.mixed_fixture(True)
        (self.root / 'ink.png').write_bytes(self.texture_png(512, 512, [bytes([90, 130, 240]*512)]*512))
        env = dict(self.env, LD_PRELOAD=os.environ['BLOODFORGE_TEST_VULKAN_FAULT_SO'])
        short = dict(env, BF_TEST_VKF_FAULT='premixed-atlas-range')
        p = self.run_cli('-o', self.out, env=short, code=1)
        self.assertIn('insufficient storage buffer range', p.stderr)
        self.assertFalse(self.out.exists())
        alloc = dict(env, BF_TEST_VKF_FAULT='allocation')
        p = self.run_cli('-o', self.out, env=alloc, code=1)
        self.assertIn('storage allocation exceeds v1/device limit', p.stderr)
        self.assertFalse(self.out.exists())
        exact = dict(env, BF_TEST_VKF_FAULT='mixed-atlas-range')
        self.assertIn('completed compute/fence/readback', self.run_cli('--probe', env=exact).stderr)
        self.project['nodes'].pop()  # The same atlas fits the lower cap with a single light.
        self.scene.write_text(json.dumps(self.project))
        self.assertIn('completed compute/fence/readback', self.run_cli('--probe', env=short).stderr)

    @unittest.skipUnless(os.getenv('BLOODFORGE_TEST_VULKAN_PRECOMBINED_CORE'), 'requires frozen pre-combined CLI and module')
    def test_precombined_module_refuses_combined_route_before_device(self):
        self.directional_texture_fixture()
        exe = self.with_legacy_module()
        dead = dict(self.env, VK_ICD_FILENAMES=str(self.root / 'no-icd.json'))
        before = set(self.root.rglob('*'))
        for flags in [('-o', self.out), ('--probe',)]:
            p = self.run_cli(*flags, binary=exe, env=dead, code=1)
            self.assertIn('adjacent module does not support project directional lights with textures', p.stderr)
            self.assertNotIn('vkCreateInstance', p.stderr)
            self.assertEqual(set(self.root.rglob('*')), before)

    def with_legacy_module(self, old=None):
        name = 'bloodforge-vulkan-finals-v1.so'
        exe = self.root / 'bloodforge'
        shutil.copy2(BIN, exe)
        old = Path(old or os.environ['BLOODFORGE_TEST_VULKAN_PRECOMBINED_CORE'])
        shutil.copyfile(old.with_name(name), self.root / name)
        return exe

    @unittest.skipUnless(os.getenv('BLOODFORGE_TEST_VULKAN_PRECOMBINED_CORE'), 'requires frozen pre-combined CLI and module')
    def test_precombined_stage_abi_and_exr_bytes(self):
        self.assert_legacy_stage_bytes(os.environ['BLOODFORGE_TEST_VULKAN_PRECOMBINED_CORE'],
                                       ('unlit', 'point', 'texture', 'texture-unlit', 'directional', 'combined-cpu'))

    @unittest.skipUnless(os.getenv('BLOODFORGE_TEST_VULKAN_PREMIXED_CORE'), 'requires frozen pre-mixed CLI and module')
    def test_premixed_stage_bytes_and_resume(self):
        self.assert_legacy_stage_bytes(os.environ['BLOODFORGE_TEST_VULKAN_PREMIXED_CORE'],
                                       ('unlit', 'point', 'texture', 'texture-unlit', 'directional',
                                        'directional-texture', 'mixed-cpu'), resume=True)

    @unittest.skipUnless(os.getenv('BLOODFORGE_TEST_VULKAN_PREDISK_CORE'), 'requires frozen pre-disk CLI and module')
    def test_predisk_stage_abi_bytes_and_resume(self):
        self.assert_legacy_stage_bytes(os.environ['BLOODFORGE_TEST_VULKAN_PREDISK_CORE'],
                                       ('unlit', 'point', 'texture', 'texture-unlit', 'directional',
                                        'directional-texture', 'mixed', 'mixed-texture', 'mixed-cpu',
                                        'disk-cpu'), resume=True)

    @unittest.skipUnless(os.getenv('BLOODFORGE_TEST_VULKAN_DISK_BASE_CORE'), 'requires frozen disk-only baseline')
    def test_disk_base_stage_abi_bytes_and_resume(self):
        self.assert_legacy_stage_bytes(os.environ['BLOODFORGE_TEST_VULKAN_DISK_BASE_CORE'],
                                       ('unlit', 'point', 'texture', 'texture-unlit', 'directional',
                                        'directional-texture', 'mixed', 'mixed-texture', 'disk',
                                        'disk-combined-cpu'), resume=True)

    def assert_legacy_stage_bytes(self, old, kinds, resume=False):
        for kind in kinds:
            with self.subTest(kind=kind):
                self.setUp()
                if kind == 'point':
                    self.sequence_fixture(point=True)
                    self.args += ['--end', '.125']
                elif kind in ('texture', 'texture-unlit'):
                    self.texture_fixture(point=(kind == 'texture'))
                elif kind == 'directional':
                    self.directional_fixture()
                elif kind in ('directional-texture', 'combined-cpu'):
                    self.directional_texture_fixture()
                elif kind in ('mixed', 'mixed-texture', 'mixed-cpu'):
                    self.mixed_fixture(kind != 'mixed')
                elif kind.startswith('disk'):
                    self.disk_fixture()
                    if kind == 'disk-combined-cpu':
                        self.add_disk_texture()
                        self.add_disk_sun()
                backend = 'cpu' if kind.endswith('-cpu') else 'vulkan-software'
                baseline = self.root / 'baseline'
                self.run_cli('-o', baseline, binary=old, backend=backend)
                names = sorted(p.name for p in baseline.glob('*.exr'))
                self.assertTrue(names)
                for i, exe in enumerate((BIN,) if backend == 'cpu' else (BIN, self.with_legacy_module(old))):
                    job = self.root / f'job-{i}'
                    self.run_cli('-o', job, binary=exe, backend=backend)
                    self.assertEqual(sorted(p.name for p in job.glob('*.exr')), names)
                    if backend == 'cpu' or (i == 1 and kind in ('unlit', 'point')):
                        read = Path.read_bytes
                        self.assertEqual((job / 'job.txt').read_bytes(), (baseline / 'job.txt').read_bytes())
                    else:
                        read = exr_bytes_without_job
                    for name in names:
                        self.assertEqual(hashlib.sha256(read(job / name)).digest(),
                                         hashlib.sha256(read(baseline / name)).digest(), name)
                    if resume and i == 1 and kind in ('unlit', 'point'):
                        missing = baseline / names[0]
                        exact = missing.read_bytes()
                        missing.unlink()
                        before = self.retained_files(baseline)
                        self.run_cli('--resume', '-o', baseline, binary=exe)
                        self.assertEqual(missing.read_bytes(), exact)
                        after = self.retained_files(baseline)
                        self.assertEqual({k: after[k] for k in before}, before)

    @unittest.skipUnless(os.getenv('BLOODFORGE_TEST_VULKAN_PREMIXED_CORE'), 'requires frozen pre-mixed module')
    def test_old_module_refuses_mixed_before_device_or_job(self):
        exe = self.with_legacy_module(os.environ['BLOODFORGE_TEST_VULKAN_PREMIXED_CORE'])
        dead = dict(self.env, VK_ICD_FILENAMES=str(self.root / 'no-icd.json'))
        for textured in (False, True):
            with self.subTest(textured=textured):
                self.setUp()
                self.mixed_fixture(textured)
                before = set(self.root.rglob('*'))
                p = self.run_cli('-o', self.out, binary=exe, env=dead, code=1)
                expected = 'adjacent module does not support mixed project lights' + (' with textures' if textured else '')
                self.assertIn(expected + '; rebuild vulkan-finals-module', p.stderr)
                self.assertNotIn('vkCreateInstance', p.stderr)
                self.assertEqual(set(self.root.rglob('*')), before)

    def test_directional_png_hdr_uv_and_moving_shadow(self):
        _, texels = self.directional_texture_fixture()
        p = self.run_cli('-o', self.out)
        self.assertIn('vulkan-software (CPU device) device=llvmpipe', p.stderr)
        self.assertEqual(len(re.findall(r'completed compute/fence/readback .*shadows=[1-9][0-9]*', p.stderr)), 3)
        self.assertIn('renderer=vulkan-software-stage-directional-texture-1:', (self.out / 'job.txt').read_text())
        cpu = self.root / 'cpu'
        self.run_cli('-o', cpu, backend='cpu')

        def witness(job, i):
            w, h, rgb, tags = read_exr(job / f'frame-{i:06}.exr')
            self.assertEqual((w, h), (64, 64))
            self.assertEqual(tags['bfSavedFrame'], ('int', struct.pack('<i', i+1)))
            return rgb

        def hash32(n):
            n = ((n ^ (n >> 16)) * 0x7feb352d) & 0xffffffff
            n = ((n ^ (n >> 15)) * 0x846ca68b) & 0xffffffff
            return n ^ (n >> 16)

        def unit(v):
            length = math.sqrt(sum(a*a for a in v))
            return [a / length for a in v]

        def linear(byte):
            x = byte / 255
            return x / 12.92 if x <= .04045 else ((x + .055) / 1.055)**2.4

        def expected(x, y, wi, power):
            # Analytic intersection with z=-4 and known planar box mapping;
            # independent wrapped sRGB decode, bilerp and roughness=1 GGX.
            rng = hash32(y*64+x)
            total = [0., 0., 0.]
            step = 0x9e3779b9
            for _ in range(4):
                jx, jy = [(hash32((rng+i*step) & 0xffffffff) >> 8)/2**24 for i in (1, 2)]
                rng = (rng+5*step) & 0xffffffff
                sx, sy = 2*(x+jx)/64-1, 1-2*(y+jy)/64
                tx, ty = (.5+.4*sx)*3-.5, (.5-.4*sy)*2-.5
                ix, iy = math.floor(tx), math.floor(ty)
                fx, fy = tx-ix, ty-iy
                wo = unit((-sx, -sy, 1))
                half = unit([a+b for a, b in zip(wo, wi)])
                f = .04 + .96*(1-sum(a*b for a, b in zip(wo, half)))**5
                for c, tint in enumerate((.8, .61, .37)):
                    tex = sum(a*b*linear(texels[((iy+dy)%2)*3+(ix+dx)%3][c])
                              for dx, a in enumerate((1-fx, fx)) for dy, b in enumerate((1-fy, fy)))
                    total[c] += power[c]*wi[2]/(4*math.pi)*(tint*tex*(1-f)+f/((1+wo[2])*(1+wi[2])))
            return total

        for i, power in enumerate([(12, 6, 3), (12, 6, 3), (6, 12, 24)]):
            device, ref = witness(self.out, i), witness(cpu, i)
            self.assertGreater(max(map(max, device)), 1)
            for x, y in [(0, 10), (15, 16), (31, 28), (43, 39), (63, 51)]:
                at = y*64+x
                target = expected(x, y, (.6 if i == 0 else -.6, 0, .8), power)
                for got, want, host in zip(device[at], target, ref[at]):
                    self.assertAlmostEqual(got, want, delta=6e-5, msg=(i, x, y))
                    self.assertAlmostEqual(got, host, delta=6e-5, msg=(i, x, y))

        # Behind the camera at z=96, beyond the lamp and camera far plane.
        # From the center, opposite directions reach x=+/-75 there.
        wall = self.geom.read_text()
        self.project['nodes'].append(dict(name='Block', material='absorber'))
        self.scene.write_text(json.dumps(self.project))
        at = 32*64+32
        for x, shadowed in [(75, (0,)), (-75, (1, 2))]:
            self.geom.write_text(wall+f'box Block 2 2 .2\nmove Block {x} 0 96\n')
            blocked = self.root / f'blocked-{x}'
            self.run_cli('-o', blocked)
            for i in (0, 1, 2):
                want = (0, 0, 0) if i in shadowed else witness(self.out, i)[at]
                self.assertEqual(witness(blocked, i)[at], want, (x, i))

    def test_textured_point_hdr_matches_independent_uv_and_brdf(self):
        _, texels = self.texture_fixture()
        p = self.run_cli('-o', self.out)
        self.assertIn('vulkan-software (CPU device) device=llvmpipe', p.stderr)
        self.assertIn('completed compute/fence/readback', p.stderr)
        w, h, pixels, _ = read_exr(self.out / 'frame-000000.exr')
        self.assertEqual((w, h), (64, 64))

        def hash32(n):
            n = ((n ^ (n >> 16)) * 0x7feb352d) & 0xffffffff
            n = ((n ^ (n >> 15)) * 0x846ca68b) & 0xffffffff
            return n ^ (n >> 16)

        def unit(v):
            length = math.sqrt(sum(a*a for a in v))
            return [a / length for a in v]

        def srgb(byte):
            x = byte / 255
            return x / 12.92 if x <= .04045 else ((x + .055) / 1.055)**2.4

        # Intersect each jittered ray with the independently known plane z=-4.
        # Local box axes map [-5,+5] to [0,1]. Sample an asymmetric 3x2 grid
        # in linear RGB, including the U repeat seam, then evaluate direct GGX.
        def expected(x, y):
            rng = hash32(y*w+x)
            total = [0., 0., 0.]
            step = 0x9e3779b9
            for _ in range(4):
                jx, jy = [(hash32((rng+i*step) & 0xffffffff) >> 8)/2**24 for i in (1, 2)]
                rng = (rng+5*step) & 0xffffffff
                sx, sy = 2*(x+jx)/w-1, 1-2*(y+jy)/h
                px, py = 4*sx, 4*sy
                u, v = .5+px/10, .5+py/10
                tx, ty = u*3-.5, (1-v)*2-.5
                ix, iy = math.floor(tx), math.floor(ty)
                fx, fy = tx-ix, ty-iy
                to_light = [-px, -py, 2-1e-5]
                wo, wi = unit([-sx, -sy, 1]), unit(to_light)
                half = unit([a+b for a, b in zip(wo, wi)])
                f = .04 + .96*(1-sum(a*b for a, b in zip(wo, half)))**5
                weight = 256 * wi[2] / (4 * math.pi * sum(a*a for a in to_light))
                for c, tint in enumerate((.8, .61, .37)):
                    tex = sum(a*b*srgb(texels[((iy+dy)%2)*3+(ix+dx)%3][c])
                              for dx, a in enumerate((1-fx, fx)) for dy, b in enumerate((1-fy, fy)))
                    total[c] += weight*(tint*tex*(1-f) + f/((1+wo[2])*(1+wi[2])))
            return total

        for x, y in [(0, 10), (15, 16), (31, 28), (43, 39), (63, 51)]:
            for got, want in zip(pixels[y*w+x], expected(x, y)):
                self.assertAlmostEqual(got, want, delta=6e-5, msg=(x, y, pixels[y*w+x]))
        self.assertGreater(max(pixels[28*w+31]), 1)

    def test_textured_jpeg_indirect_uses_second_atlas_entry(self):
        self.texture_fixture(point=False)
        shutil.copyfile(Path(__file__).with_name('fixtures') / 'author-tile.jpg', self.root / 'tile.jpg')
        # The JPEG is the second sorted name, not the first decoded texel span.
        self.project['textures']['jpeg'] = 'tile.jpg'
        self.project['materials']['paint']['texture'] = 'jpeg'
        self.scene.write_text(json.dumps(self.project))
        cpu = self.root / 'cpu'
        self.run_cli('-o', cpu, backend='cpu')
        p = self.run_cli('-o', self.out)
        self.assertRegex(p.stderr, r'escapes=[1-9][0-9]* shadows=0')
        name = 'frame-000000.exr'
        a, b = [read_exr(d / name)[2] for d in (cpu, self.out)]
        self.assertGreater(max(max(rgb) for rgb in b), 1)
        for x, y in [(9, 11), (22, 39), (31, 31), (53, 52)]:
            for want, got in zip(a[y*64+x], b[y*64+x]):
                self.assertAlmostEqual(got, want, delta=2e-4, msg=(x, y))

    def test_directional_jpeg_adds_indirect_to_lit_receiver(self):
        self.directional_texture_fixture()
        shutil.copyfile(Path(__file__).with_name('fixtures') / 'author-tile.jpg', self.root / 'tile.jpg')
        self.project['textures']['jpeg'] = 'tile.jpg'
        self.project['materials']['receiver']['texture'] = 'jpeg'  # second atlas entry
        self.scene.write_text(json.dumps(self.project))
        direct = self.root / 'direct'
        self.run_cli('-o', direct)
        self.project['finals_look']['environment_strength'] = 4
        self.scene.write_text(json.dumps(self.project))
        cpu = self.root / 'cpu'
        self.run_cli('-o', cpu, backend='cpu')
        p = self.run_cli('-o', self.out)
        self.assertRegex(p.stderr, r'escapes=[1-9][0-9]* shadows=[1-9][0-9]*')
        for i in (0, 1, 2):
            name = f'frame-{i:06}.exr'
            lit, host, direct_only = [read_exr(d / name)[2] for d in (self.out, cpu, direct)]
            for x, y in [(9, 11), (22, 39), (31, 31), (53, 52)]:
                at = y*64+x
                self.assertGreater(max(lit[at]), max(direct_only[at])+.1)
                for got, want in zip(lit[at], host[at]):
                    self.assertAlmostEqual(got, want, delta=2e-4, msg=(i, x, y))

    def test_textured_resume_binds_asset_module_and_executable_bytes(self):
        texture, _ = self.texture_fixture()
        self.assert_texture_resume_identity(texture)

    def test_directional_texture_resume_binds_asset_module_and_executable_bytes(self):
        texture, _ = self.directional_texture_fixture()
        self.assert_texture_resume_identity(texture)

    def test_mixed_texture_resume_binds_asset_module_and_executable_bytes(self):
        self.mixed_fixture(True)
        self.assert_texture_resume_identity(self.root / 'ink.png')

    def assert_texture_resume_identity(self, texture):
        del self.args[-2:]
        self.project['tracks'].append(dict(node='Wall', path='translation', frames=[0, 2],
                                           values=[[0, 0, 0], [.8, .3, 0]]))
        self.scene.write_text(json.dumps(self.project))
        self.run_cli('--end', '.375', '-o', self.out)
        original = self.retained_files(self.out)
        missing = self.out / 'frame-000001.exr'
        bytes_before = missing.read_bytes()
        a, b = [read_exr(self.out / f'frame-{i:06}.exr')[2][28*64+31] for i in (0, 1)]
        self.assertGreater(max(abs(x-y) for x, y in zip(a, b)), .01)
        missing.unlink()
        prefix = self.retained_files(self.out)
        saved = texture.read_bytes()

        def refuse(binary=BIN):
            p = self.run_cli('--end', '.375', '--resume', '-o', self.out, binary=binary, code=1)
            self.assertIn('job mismatch', p.stderr)
            self.assertNotIn('completed compute/fence/readback', p.stderr)
            self.assertEqual(self.retained_files(self.out), prefix)
            self.assertFalse(missing.exists())

        texture.write_bytes(self.texture_png(3, 2, [bytes([128, 91, 200]*3)]*2))
        refuse()
        texture.write_bytes(saved)
        p = self.run_cli('--end', '.375', '--resume', '-o', self.out, backend='cpu', code=1)
        self.assertIn('job mismatch', p.stderr)
        self.assertEqual(self.retained_files(self.out), prefix)
        module = 'bloodforge-vulkan-finals-v1.so'
        # Trailing bytes do not change ELF loadable segments but must change identity.
        for changed in ('bloodforge', module):
            alt = self.root / ('changed-' + changed)
            alt.mkdir()
            exe = alt / 'bloodforge'
            shutil.copyfile(BIN, exe)
            exe.chmod(0o700)
            shutil.copyfile(Path(BIN).resolve().with_name(module), alt / module)
            with (alt / changed).open('ab') as f:
                f.write(b'\x00build identity control\x00')
            refuse(exe)

        p = self.run_cli('--end', '.375', '--resume', '-o', self.out)
        self.assertEqual(p.stderr.count('completed compute/fence/readback'), 1)
        self.assertEqual(missing.read_bytes(), bytes_before)
        keep = self.retained_files(self.out)
        self.assertEqual(original.keys(), keep.keys())
        self.assertEqual(prefix, {name: keep[name] for name in prefix})

    @unittest.skipUnless(os.getenv('BLOODFORGE_TEST_VULKAN_PRETEXTURE_CORE'), 'requires a frozen legacy module')
    def test_old_module_explicitly_refuses_project_texture_extension(self):
        self.texture_fixture()
        module = 'bloodforge-vulkan-finals-v1.so'
        exe = self.root / 'bloodforge'
        shutil.copy2(BIN, exe)
        shutil.copyfile(Path(os.environ['BLOODFORGE_TEST_VULKAN_PRETEXTURE_CORE']).with_name(module), self.root / module)
        p = self.run_cli('-o', self.out, binary=exe, code=1)
        self.assertIn('adjacent module does not support project textures', p.stderr)
        self.assertNotIn('device_uuid=', p.stderr)
        self.assertFalse(self.out.exists())

    def test_texture_admission_refuses_invalid_and_over_budget_sources(self):
        png, _ = self.texture_fixture()
        dead = dict(self.env, VK_ICD_FILENAMES=str(self.root / 'no-icd.json'))

        def refuse(diagnostic):
            p = self.run_cli('-o', self.out, env=dead, code=1)
            self.assertIn(diagnostic, p.stderr)
            self.assertNotIn('Vulkan initialization failed', p.stderr)
            self.assertFalse(self.out.exists())

        png.write_bytes(b'not a supported image')
        refuse('cannot decode ink')
        png.write_bytes(self.texture_png(1024, 1024, [bytes([90, 130, 240]*1024)]*1024))
        # Exact fit really allocates and traces on the selected software device.
        p = self.run_cli('--probe')
        self.assertEqual(json.loads(p.stdout)['frames'], 1)
        self.assertIn('completed compute/fence/readback', p.stderr)
        self.assertFalse(self.out.exists())
        (self.root / 'extra.png').write_bytes(self.texture_png(1, 1, [bytes([230, 80, 90])]))
        self.project['textures']['zz-extra'] = 'extra.png'
        self.scene.write_text(json.dumps(self.project))
        refuse('texture atlas limit (1048576 total texels) exceeded at zz-extra')
        self.project['textures'] = {'ink': 'ink.png', **{f'extra{i}': 'extra.png' for i in range(256)}}
        self.scene.write_text(json.dumps(self.project))
        refuse('at most 256 project textures')

    @unittest.skipUnless(os.getenv('BLOODFORGE_TEST_VULKAN_FAULT_SO'), 'requires preload fault shim')
    def test_textured_late_wait_failure_does_not_publish_a_partial_frame(self):
        self.texture_fixture()
        del self.args[-2:]
        trim = ('--end', '.375')
        full = self.root / 'full'
        p = self.run_cli(*trim, '-o', full)
        tiles = int(re.search(r'completed compute/fence/readback tiles=(\d+)', p.stderr)[1])
        self.assertGreaterEqual(tiles, 2)
        wait = str(tiles+2)
        env = dict(self.env, LD_PRELOAD=os.environ['BLOODFORGE_TEST_VULKAN_FAULT_SO'],
                   BF_TEST_VKF_FAULT='timeout', BF_TEST_VKF_WAIT_AT=wait)
        p = self.run_cli(*trim, '-o', self.out, env=env, code=1)
        self.assertIn(f'injected timeout after real fence {wait}', p.stderr)
        self.assertEqual(p.stderr.count('completed compute/fence/readback'), 1)
        keep = self.retained_files(self.out)
        self.assertEqual(set(keep), {'job.txt', 'frame-000000.exr'})
        self.assertEqual({p.name for p in self.out.iterdir()}, set(keep)|{'.job.txt.lock'})
        self.run_cli(*trim, '--resume', '-o', self.out)
        after = self.retained_files(self.out)
        self.assertEqual(keep, {name: after[name] for name in keep})
        self.assertEqual(set(after), set(self.retained_files(full)))
        for name in after:
            self.assertEqual((self.out / name).read_bytes(), (full / name).read_bytes())

    @unittest.skipUnless(os.getenv('BLOODFORGE_TEST_VULKAN_FAULT_SO'), 'requires preload fault shim')
    def test_textured_atlas_device_range_checked_before_job(self):
        png, _ = self.texture_fixture()
        png.write_bytes(self.texture_png(512, 512, [bytes([90, 130, 240]*512)]*512))
        env = dict(self.env, LD_PRELOAD=os.environ['BLOODFORGE_TEST_VULKAN_FAULT_SO'],
                   BF_TEST_VKF_FAULT='atlas-range')
        p = self.run_cli('-o', self.out, env=env, code=1)
        self.assertIn('insufficient storage buffer range', p.stderr)
        self.assertFalse(self.out.exists())
        # All old buffers fit the same injected limit.
        del self.project['textures'], self.project['materials']['paint']['texture']
        del self.project['nodes'][1]['uv_axes']
        self.scene.write_text(json.dumps(self.project))
        self.assertIn('completed compute/fence/readback', self.run_cli('--probe', env=env).stderr)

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
        self.project['textures'] = {'ink': 'missing.png'}
        self.scene.write_text(json.dumps(self.project))
        p = self.run_cli('-o', self.out, env=dead, code=1)
        self.assertIn('missing.png', p.stderr)
        self.assertNotIn('Vulkan initialization failed', p.stderr)
        self.assertFalse(self.out.exists())

    def test_unsupported_directional_scenes_fail_before_device_or_job(self):
        self.directional_texture_fixture()
        dead = dict(self.env, VK_ICD_FILENAMES=str(self.root / 'no-icd.json'))
        for nodes, extra, expected in [
            ([dict(name='Point', light=dict(type='point', range=10))], {}, 'finite light range'),
            ([dict(name='Extra', light=dict(type='directional'))], {}, 'at most one directional light'),
            ([], {'finals_look': {'disk_radius': 1}}, 'disk_radius requires a point light'),
        ]:
            with self.subTest(expected=expected):
                self.scene.write_text(json.dumps(dict(self.project, **extra, nodes=self.project['nodes']+nodes)))
                p = self.run_cli('-o', self.out, env=dead, code=1)
                self.assertIn(expected, p.stderr)
                self.assertNotIn('Vulkan initialization failed', p.stderr)
                self.assertFalse(self.out.exists())

        scene = dict(self.project, textures={'ink': 'corrupt.png'})
        (self.root / 'corrupt.png').write_bytes(b'not an image')
        self.scene.write_text(json.dumps(scene))
        p = self.run_cli('-o', self.out, env=dead, code=1)
        self.assertIn('textures: cannot decode ink within finals limits', p.stderr)
        self.assertNotIn('Vulkan initialization failed', p.stderr)
        self.assertFalse(self.out.exists())

        self.scene.write_text(json.dumps(self.project))
        p = self.run_cli('-o', self.out, backend='vulkan', code=1)
        self.assertIn('no Vulkan 1.1 hardware compute device', p.stderr)
        self.assertIn('no CPU fallback', p.stderr)
        self.assertFalse(self.out.exists())

        # Source frame 3 is not among probe frames 1, 2, 4, but is admitted.
        self.project['tracks'][1]['values'][-1] = 1e14
        self.scene.write_text(json.dumps(self.project))
        self.args[-1] = '.625'
        p = self.run_cli('--probe', env=dead, code=1)
        self.assertIn('frame 3: project light outside numeric limits', p.stderr)
        self.assertNotIn('Vulkan initialization failed', p.stderr)

    def test_unsupported_point_scene_refused_before_device_open(self):
        dead = dict(self.env, VK_ICD_FILENAMES=str(self.root / 'no-icd.json'))
        base_nodes = self.project['nodes'][:]
        point = dict(name='Lamp', light=dict(type='point', intensity=0))
        for nodes, extra, end, expected in [
            ([dict(name='Lamp', light=dict(type='point', range=10))], {}, '.125', 'finite light range'),
            ([point, dict(point, name='Extra')], {}, '.125', 'at most one point light'),
            ([], {'finals_look': {'disk_radius': 1}}, '.125', 'disk_radius requires a point light'),
            ([point], {'finals_look': {'disk_radius': -1}}, '.125', 'disk_radius must be zero'),
        ]:
            with self.subTest(expected=expected):
                self.project['nodes'] = base_nodes + nodes
                self.scene.write_text(json.dumps(dict(self.project, **extra)))
                self.args[-1] = end
                p = self.run_cli('-o', self.out, env=dead, code=1)
                self.assertIn(expected, p.stderr)
                self.assertFalse(self.out.exists())

    def test_disk_invalid_texture_and_invalid_late_light_refuse_before_device_or_job(self):
        self.disk_fixture()
        dead = dict(self.env, VK_ICD_FILENAMES=str(self.root / 'no-icd.json'))
        # Asset paths are checked by the shared loader before Vulkan admission.
        (self.root / 'invalid.png').write_bytes(b'not an image')
        self.project['textures'] = {'ink': 'invalid.png'}
        self.project['nodes'][2]['light']['intensity'] = 0
        self.scene.write_text(json.dumps(self.project))
        p = self.run_cli('-o', self.out, env=dead, code=1)
        self.assertIn('textures: cannot decode ink within finals limits', p.stderr)
        self.assertNotIn('Vulkan initialization failed', p.stderr)
        self.assertFalse(self.out.exists())

        self.add_disk_texture()
        self.add_disk_sun()
        self.project['tracks'] = [dict(node='Lamp', path='light.intensity', frames=[0, 3, 4],
                                      values=[0, 1e14, 0], interpolation='STEP')]
        self.scene.write_text(json.dumps(self.project))
        self.args[-1] = '.625'
        # Source indices 1,2,3,4; the sparse probe samples 1,2,4 only.
        for flags in [('--probe',), ('-o', self.out), ('--resume', '-o', self.out)]:
            trace = self.root / 'preflight.trace' if shutil.which('strace') else None
            p = self.run_cli('--time', '.125', *flags, env=dead, code=1, trace=trace)
            self.assertIn('frame 3: project light outside numeric limits', p.stderr)
            self.assertNotIn('Vulkan initialization failed', p.stderr)
            self.assertFalse(self.out.exists())
            if trace:
                syscalls = trace.read_text()
                for forbidden in ('bloodforge-vulkan-finals-v1.so', 'libvulkan', 'no-icd.json', f'"{self.out}'):
                    self.assertNotIn(forbidden, syscalls)

    @unittest.skipUnless(os.getenv('BLOODFORGE_TEST_VULKAN_DISK_BASE_CORE'), 'requires frozen disk-only baseline')
    def test_disk_base_module_refuses_all_combined_routes_before_device(self):
        for textured, directional in ((True, False), (False, True), (True, True)):
            with self.subTest(textured=textured, directional=directional):
                self.setUp()
                self.disk_fixture()
                if textured:
                    self.add_disk_texture()
                if directional:
                    self.add_disk_sun()
                exe = self.with_legacy_module(os.environ['BLOODFORGE_TEST_VULKAN_DISK_BASE_CORE'])
                dead = dict(self.env, VK_ICD_FILENAMES=str(self.root / 'no-icd.json'))
                before = set(self.root.rglob('*'))
                for flags in [('--probe',), ('-o', self.out), ('--resume', '-o', self.out)]:
                    p = self.run_cli(*flags, binary=exe, env=dead, code=1)
                    need = 'disk and directional lights' if directional else 'disk lights'
                    self.assertIn('adjacent module does not support project ' + need +
                                  (' with textures;' if textured else ';'), p.stderr)
                    self.assertNotIn('vkCreateInstance', p.stderr)
                    self.assertEqual(set(self.root.rglob('*')), before)

    @unittest.skipUnless(os.getenv('BLOODFORGE_TEST_VULKAN_PREDISK_CORE'), 'requires frozen pre-disk module')
    def test_old_module_refuses_disk_before_device_or_job(self):
        self.disk_fixture()
        old = os.environ['BLOODFORGE_TEST_VULKAN_PREDISK_CORE']
        exe = self.with_legacy_module(old)
        dead = dict(self.env, VK_ICD_FILENAMES=str(self.root / 'no-icd.json'))
        before = set(self.root.rglob('*'))
        p = self.run_cli('-o', self.out, binary=old, code=1)
        self.assertIn('Vulkan finals does not support disk lights', p.stderr)
        p = self.run_cli('-o', self.out, binary=exe, env=dead, code=1)
        self.assertIn('adjacent module does not support project disk lights', p.stderr)
        self.assertNotIn('vkCreateInstance', p.stderr)
        self.assertEqual(set(self.root.rglob('*')), before)

    def test_disk_checkpoint_binds_core_module_source_and_backend(self):
        self.disk_fixture()
        del self.args[-2:]
        trim = ('--end', '.25')
        self.run_cli(*trim, '-o', self.out)
        self.assertIn(b'vulkan-software-stage-disk-1:', (self.out / 'job.txt').read_bytes())
        missing = self.out / 'frame-000001.exr'
        exact = missing.read_bytes()
        missing.unlink()
        keep = self.retained_files(self.out)

        def refuse(binary=BIN, backend='vulkan-software'):
            p = self.run_cli(*trim, '--resume', '-o', self.out, binary=binary, backend=backend, code=1)
            self.assertIn('job mismatch', p.stderr)
            self.assertNotIn('completed compute/fence/readback', p.stderr)
            self.assertEqual(self.retained_files(self.out), keep)

        refuse(backend='cpu')
        scene = self.scene.read_bytes()
        self.project['finals_look']['disk_radius'] = 1.21
        self.scene.write_text(json.dumps(self.project))
        refuse()
        self.scene.write_bytes(scene)
        module = 'bloodforge-vulkan-finals-v1.so'
        for changed in ('bloodforge', module):
            alt = self.root / ('changed-' + changed)
            alt.mkdir()
            exe = alt / 'bloodforge'
            shutil.copy2(BIN, exe)
            shutil.copyfile(Path(BIN).resolve().with_name(module), alt / module)
            with (alt / changed).open('ab') as f:
                f.write(b'\x00disk identity control\x00')
            refuse(binary=exe)

        p = self.run_cli(*trim, '--resume', '-o', self.out)
        self.assertEqual(p.stderr.count('completed compute/fence/readback'), 1)
        self.assertEqual(missing.read_bytes(), exact)
        current = self.retained_files(self.out)
        self.assertEqual({name: current[name] for name in keep}, keep)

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

    @unittest.skipUnless(os.getenv('BLOODFORGE_TEST_VULKAN_FAULT_SO'), 'requires preload fault shim')
    def test_late_fence_fault_preserves_only_completed_frames(self):
        self.sequence_fixture(point=True)
        full = self.root / 'full'
        p = self.run_cli('-o', full)
        tiles = int(re.search(r'completed compute/fence/readback tiles=(\d+)', p.stderr)[1])
        self.assertGreaterEqual(tiles, 2)
        wait = str(2*tiles+2)  # second tile of frame 2, after frames 0 and 1 published
        for fault, reason in [('timeout', '(timeout)'), ('lost', '(device lost)')]:
            with self.subTest(fault=fault):
                out = self.root / fault
                env = dict(self.env, LD_PRELOAD=os.environ['BLOODFORGE_TEST_VULKAN_FAULT_SO'],
                           BF_TEST_VKF_FAULT=fault, BF_TEST_VKF_WAIT_AT=wait)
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

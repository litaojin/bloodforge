"""Read linear project finals from the compiled CLI with no runtime tools."""
import hashlib
import json
import math
import os
from pathlib import Path
import signal
import struct
import subprocess
import time
import tempfile
import unittest

from test_blend_finals import BIN, read_exr


class ProjectFinals(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.geom = self.root / 'set.bf'
        self.geom.write_text('box Bar 1.6 .4 .2\nmove Bar .5 0 0\nbox Back 7 7 .2\nmove Back 0 0 -5\ncolor Back 0 0 1\n')
        self.scene = self.root / 'set.bfs.json'
        self.project = dict(version=1, geometry='set.bf', fps=8, duration=1,
                            materials={'red': dict(base_color=[1, 0, 0, 1])},
                            nodes=[dict(name='A', camera=dict(yfov_degrees=90)),
                                   dict(name='B', camera=dict(yfov_degrees=90), translation=[1, 0, 0]),
                                   dict(name='Rig'), dict(name='Bar', parent='Rig', material='red')],
                            events=[dict(id='turn', frame=3)],
                            tracks=[dict(node='Rig', path='translation', interpolation='STEP',
                                         frames=[0, dict(event='turn', offset=0), 6],
                                         values=[[-1.5, 0, -3], [0, 0, -3], [0, 0, -7]])],
                            shots=[dict(id='one', camera='A', start=0, end=4),
                                   dict(id='two', camera='B', start=4, end=8)])
        q = math.sqrt(.5)
        self.project['tracks'].extend([
            dict(node='Rig', path='rotation', interpolation='STEP', frames=[0, 3],
                 values=[[0, 0, 0, 1], [0, 0, q, q]]),
            dict(node='Bar', path='scale', interpolation='STEP', frames=[0, 3],
                 values=[[1, 1, 1], [1.5, 1, 1]]),
            dict(node='B', path='translation', frames=[4, 6], values=[[1, 0, 0], [0, 0, 0]])])
        self.scene.write_text(json.dumps(self.project))
        self.args = [BIN, 'stage', 'finals', self.scene, '--shots', '--width', '64', '--height', '64',
                     '--spp', '4', '--depth', '2']
        self.out = self.root / 'job'

    def cli(self, *args, code=0):
        env = {'PATH': '/nonexistent', 'CUDA_VISIBLE_DEVICES': getattr(self, 'gpu', ''),
               'CUDA_CACHE_DISABLE': '1'}
        p = subprocess.run([*self.args, *args], cwd=self.root, env=env,
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(p.returncode, code, p.stderr)
        if code:
            self.assertEqual(p.stdout, '')
        return p

    def test_cuda_requires_explicit_visible_uuid(self):
        device = 'GPU-00000000-0000-0000-0000-000000000000'
        flags = ['--backend=cuda', '--device', device]
        self.assertIn('CUDA', self.cli(*flags, '-o', self.out, code=1).stderr)
        for bad in [flags[:1], flags[1:], flags + ['--threads=1'],
                    flags[:-1] + ['0'], flags + ['--backend=cpu']]:
            self.cli(*bad, '-o', self.out, code=2)
        self.assertFalse(self.out.exists())

    @unittest.skipUnless(os.getenv('BLOODFORGE_TEST_CUDA_UUID'), 'opt in with an idle GPU UUID')
    def test_cuda_shots(self):
        self.gpu = os.environ['BLOODFORGE_TEST_CUDA_UUID']
        flags = ['--backend', 'cuda', '--device=' + self.gpu]
        self.args.extend(flags)
        self.check_shots([])
        job = (self.out / 'job.txt').read_text()
        self.assertIn('renderer=cuda-stage-affine-solid-1:', job)
        self.assertIn(self.gpu, job)
        self.assertIn('CUDA', self.cli('--probe').stderr)
        self.cli('--resume', '-o', self.out)
        del self.args[-len(flags):]
        self.assertIn('job mismatch', self.cli('--resume', '-o', self.out, code=1).stderr)

    @unittest.skipUnless(os.getenv('BLOODFORGE_TEST_CUDA_UUID'), 'opt in with an idle GPU UUID')
    def test_cuda_bounce_precision(self):
        # Faceted spheres against a contrasting wall: small direction changes
        # can switch the next hit and shift all subsequent random draws.
        self.geom.write_text('box Wall 14 14 .2\nmove Wall 0 0 -6\ncolor Wall .1 .3 1\n' + ''.join(
            f'sphere Ball{i} .93 16 8\nmove Ball{i} {x} {y} -4\ncolor Ball{i} 1 .3 .1\n'
            for i, (x, y) in enumerate(((-1, -1), (-1, 1), (1, -1), (1, 1)))))
        scene = dict(version=1, geometry='set.bf', fps=1, duration=1,
                     nodes=[dict(name='A', camera=dict(yfov_degrees=58))],
                     shots=[dict(id='one', camera='A', start=0, end=1)])
        self.scene.write_text(json.dumps(scene))
        self.args = [BIN, 'stage', 'finals', self.scene, '--shots', '--width', '512',
                     '--height', '512', '--spp', '32', '--depth', '3']
        self.cli('--threads', '4', '-o', self.out)
        self.gpu = os.environ['BLOODFORGE_TEST_CUDA_UUID']
        cuda = self.root / 'cuda'
        result = self.cli('--backend', 'cuda', '--device', self.gpu, '-o', cuda)
        self.assertIn(self.gpu, result.stderr)
        a, b = (read_exr(d / 'frame-000000.exr')[2] for d in (self.out, cuda))
        for image in (a, b):
            self.assertEqual(len(image), 512 * 512)
            self.assertTrue(all(math.isfinite(x) for pixel in image for x in pixel))
            self.assertTrue(any(red > 2 * blue for red, _, blue in image))
            self.assertTrue(any(blue > 2 * red for red, _, blue in image))
        worst = max((abs(x - y), i, c) for i, (p, q) in enumerate(zip(a, b))
                    for c, (x, y) in enumerate(zip(p, q)))
        self.assertLess(worst[0], 1e-5, worst)

    @unittest.skipUnless(os.getenv('BLOODFORGE_TEST_CUDA_UUID'), 'opt in with an idle GPU UUID')
    def test_cuda_point_precision(self):
        # A nearby point light amplifies rounding in the glossy lobe and falloff.
        self.geom.write_text('box Wall 10 10 .2\nmove Wall 0 0 -4.1\ncolor Wall 1 .6 .2\n'
                             'box Floor 10 .2 10\nmove Floor 0 -.35 -4\ncolor Floor .9 .8 .7\n')
        self.project.update(nodes=[self.project['nodes'][0], dict(name='Lamp', translation=[.2, .1, -3.7],
                                  light=dict(type='point', intensity=400))],
                            shots=[dict(id='one', camera='A', start=0, end=8)], tracks=[])
        self.scene.write_text(json.dumps(self.project))
        self.args.extend(['--end', '.125'])
        self.cli('-o', self.out)
        self.gpu = os.environ['BLOODFORGE_TEST_CUDA_UUID']
        cuda = self.root / 'cuda'
        result = self.cli('--backend', 'cuda', '--device', self.gpu, '-o', cuda)
        self.assertIn(self.gpu, result.stderr)
        a, b = (read_exr(d / 'frame-000000.exr')[2] for d in (self.out, cuda))
        for image in (a, b):
            self.assertEqual(len(image), 64 * 64)
            self.assertTrue(all(math.isfinite(x) and x >= 0 for pixel in image for x in pixel))
            self.assertGreater(max(p[0] for p in image), 10)
        worst = max((abs(x - y), i, c) for i, (p, q) in enumerate(zip(a, b))
                    for c, (x, y) in enumerate(zip(p, q)))
        self.assertLess(worst[0], 1e-5, worst)

    def test_texture(self):
        self.check_texture()

    @unittest.skipUnless(os.getenv('BLOODFORGE_TEST_CUDA_UUID'), 'opt in with an idle GPU UUID')
    def test_cuda_texture(self):
        self.gpu = os.environ['BLOODFORGE_TEST_CUDA_UUID']
        self.args.extend(['--backend', 'cuda', '--device', self.gpu])
        self.check_texture()

    def check_texture(self):
        import zlib

        def chunk(tag, data):
            return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', zlib.crc32(tag + data))

        def png(rgb, size=1):
            raw = b''.join(b'\0' + bytes(rgb[i:i+3*size]) for i in range(0, len(rgb), 3*size))
            return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>2I5B', size, size, 8, 2, 0, 0, 0))
                    + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b''))

        tint = [.4, .7, .8]
        rgb = [128, 198, 10]
        def linear(x):
            return x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4

        mat = self.project['materials']['red']
        mat.update(base_color=[t * linear(c / 255) for t, c in zip(tint, rgb)] + [1],
                   roughness=.32, metallic=.45)
        self.scene.write_text(json.dumps(self.project))
        self.cli('-o', self.root / 'reference')
        mat.update(texture='ink', base_color=tint + [1])
        image = self.root / 'ink.png'
        image.write_bytes(png(rgb))
        self.project['textures'] = {'ink': image.name}
        self.project['nodes'][-1]['uv_axes'] = 'xy'
        self.scene.write_text(json.dumps(self.project))
        self.cli('-o', self.out)
        for i in range(8):
            a, b = (read_exr(d / f'frame-{i:06}.exr')[2] for d in (self.out, self.root / 'reference'))
            self.assertLess(max(abs(x-y) for p, q in zip(a, b) for x, y in zip(p, q)), 1e-5)
        before = self.fingerprints()
        image.write_bytes(png([128, 198, 11]))
        self.assertIn('job mismatch', self.cli('--resume', '-o', self.out, code=1).stderr)
        self.assertEqual(before, self.fingerprints())
        image.write_bytes(png(rgb))
        self.cli('--resume', '-o', self.out)
        self.assertEqual(before, self.fingerprints())

        # Top-left red, top-right green, bottom blue. The sampled landmarks
        # must follow a quarter turn and nonuniform parent/child motion.
        self.geom.write_text('box Bar 1.6 1.6 .2\nmove Bar .5 0 0\n')
        mat.update(base_color=[1]*4, roughness=.7, metallic=0)
        self.scene.write_text(json.dumps(self.project))
        image.write_bytes(png([255 if c == (2 if y >= 4 else int(x >= 4)) else 0
                               for y in range(8) for x in range(8) for c in range(3)], 8))
        target = self.root / 'motion'
        self.cli('-o', target)
        for frame, landmarks in [(0, [(16, 27), (25, 27), (16, 36)]),
                                 (3, [(27, 30), (27, 17), (36, 30)])]:
            pixels = read_exr(target / f'frame-{frame:06}.exr')[2]
            for channel, (x, y) in enumerate(landmarks):
                pixel = pixels[y*64+x]
                self.assertGreater(pixel[channel], 2*(sum(pixel)-pixel[channel]), (frame, x, y, pixel))

    def test_shots(self):
        self.check_shots(['--threads', '1'])

    def check_shots(self, threads):
        self.assertEqual(self.cli('-o', self.out).stdout, f'{self.out}\n')
        frames = sorted(self.out.glob('*.exr'))
        self.assertEqual(len(frames), 8)
        self.assertEqual(read_exr(frames[0])[:2], (64, 64))
        trim = self.root / 'trim'
        self.cli('--time=.25', '--end', '.875', *threads, '-o', trim)
        # At z=-3 the focal length is 32 px. After the event the bar spans
        # world Y [-.45,1.95], not [-.3,1.3]; at 4 the eye jumps one metre.
        centers = [(16, 32)]*3 + [(32, 12), (21, 12), (26, 12), None, None]
        for i, path in enumerate(frames):
            w, h, rgb, tags = read_exr(path)
            self.assertEqual(tags['bfSavedFrame'], ('int', struct.pack('<i', i)))
            self.assertEqual(tags['bfClipIndex'], ('int', struct.pack('<i', i)))
            for x, y in set(centers[:-2]):
                r, g, b = rgb[y*w+x]
                if (x, y) == centers[i]:
                    self.assertGreater(r, max(.2, 3*b), (i, x, y, r, g, b))
                else:
                    self.assertGreater(b, max(.2, 3*r), (i, x, y, r, g, b))
            if 2 <= i < 7:
                partial = trim / f'frame-{i-2:06}.exr'
                attrs = read_exr(partial)[3]
                self.assertEqual(attrs['bfSavedFrame'], tags['bfSavedFrame'])
                self.assertEqual(attrs['bfClipIndex'], ('int', struct.pack('<i', i-2)))
                size = (12*w+8)*h
                self.assertEqual(path.read_bytes()[-size:], partial.read_bytes()[-size:])

    def test_probe_and_usage(self):
        probe = json.loads(self.cli('--probe').stdout)
        self.assertEqual([probe[k] for k in ('width', 'height', 'frames', 'fps')], [64, 64, 8, 8])
        self.assertEqual([(r['index'], r['saved_frame']) for r in probe['probes']], [(0, 0), (3, 3), (7, 7)])
        self.assertGreater(probe['prepare_ns'], 0)
        self.assertGreater(probe['estimated_trace_ns'], 0)
        for flags in [('--resume',), ('-o', self.out), ('--shots',), ('--camera', 'A'),
                      ('--fps', '24'), ('--backend', 'egl'), ('--exposure', '1')]:
            self.cli('--probe', *flags, code=2)
        self.args.remove('--shots')
        self.cli('--probe', code=2)
        self.cli('--probe', '--shots=yes', code=2)
        self.assertFalse(self.out.exists())

    def refused(self, reason, *args):
        for flags in [('--probe',), ('-o', self.out), ('--resume', '-o', self.out)]:
            self.assertIn(reason, self.cli(*args, *flags, code=1).stderr)
            self.assertFalse(self.out.exists())

    def test_intermediate_pose_before_job_access(self):
        # Frame 1 is not timed by --probe. Both ends and frame 3 are valid.
        scale = dict(node='A', path='scale', frames=[0, 1, 2],
                     values=[[1, 1, 1], [2, 1, 1], [1, 1, 1]])
        self.project['tracks'].append(scale)
        self.scene.write_text(json.dumps(self.project))
        self.refused('frame 1 requires a rigid camera')
        self.cli('--time', '.25', '--probe')
        scale.update(node='Rig', values=[[1, 1, 1], [1, 1, 1e-12], [1, 1, 1]])
        self.scene.write_text(json.dumps(self.project))
        self.refused('frame 1: degenerate triangle')
        self.cli('--time', '.25', '--probe')
        scale.update(node='A', frames=[0, 4, 5], interpolation='STEP')
        self.scene.write_text(json.dumps(self.project))
        self.cli('--probe')  # outgoing camera ceases to be rigid at the cut

    def look_frame(self, name, **look):
        self.project['finals_look'] = look
        self.scene.write_text(json.dumps(self.project))
        dest = self.root / name
        self.cli('--end', '.125', '-o', dest)
        return read_exr(dest / 'frame-000000.exr')[2]

    def test_linear_look(self):
        self.geom.write_text('box Back 12 12 .2\nmove Back 0 0 -4\ncolor Back 1 1 1\n')
        self.project.update(nodes=self.project['nodes'][:2], tracks=[])
        neutral = self.look_frame('white')
        opts = dict(environment_color=[.25, .5, 1], environment_strength=2)
        tinted = self.look_frame('color', **opts)
        bright = self.look_frame('plus', exposure_ev=1, **opts)
        self.assertGreater(max(map(max, bright)), 1)
        for w, t, b in zip(neutral, tinted, bright):
            for i, gain in enumerate((.5, 1, 2)):
                self.assertAlmostEqual(w[i]*gain, t[i], delta=1e-5)
                self.assertEqual(t[i]*2, b[i])
        self.assertEqual(max(map(max, self.look_frame('dark', environment_strength=0))), 0)
        self.cli('--end', '.125', '--resume', '-o', self.root / 'plus', code=1)

    def test_bad_look(self):
        for bad in [dict(environment_color=[1, -1, 0]), dict(environment_strength=-1),
                    dict(disk_radius=-1), dict(disk_radius=.1), dict(disk_radius=1001),
                    dict(exposure_ev=17), dict(exposure_ev='1'), dict(typo=1)]:
            self.project['finals_look'] = bad
            self.scene.write_text(json.dumps(self.project))
            self.refused('finals_look')

    @unittest.skipUnless(os.getenv('BLOODFORGE_TEST_CUDA_UUID'), 'opt in with an idle GPU UUID')
    def test_cuda_look(self):
        self.gpu = os.environ['BLOODFORGE_TEST_CUDA_UUID']
        self.args.extend(['--backend', 'cuda', '--device', self.gpu])
        self.test_linear_look()
        self.test_disk_shadow()

    def test_disk_shadow(self):
        # z=-2 blocker projects to x≈±.6 on the z=-4 receiver.
        # Radius .45 widens both edges but leaves a central umbra.
        self.geom.write_text('box Wall 10 10 .2\nmove Wall 0 0 -4.1\ncolor Wall 1 1 1\n'
                             'box Stop .6 2 .02\nmove Stop 1 0 -2\ncolor Stop 0 0 0\n')
        self.project.update(nodes=[self.project['nodes'][0], dict(name='Desk', translation=[2, 0, 0],
                            light=dict(type='point', intensity=320))], tracks=[],
                            shots=[dict(id='one', camera='A', start=0, end=8)])
        self.args[self.args.index('--spp')+1] = '256'
        def row(name, radius):
            rgb = self.look_frame(name, environment_strength=0, disk_radius=radius)
            return [rgb[32*64+x][0] for x in range(64)]
        hard, soft = row('hard', 0), row('soft', .45)
        self.assertEqual(hard[29], 0)
        self.assertEqual(soft[31], 0)
        self.assertGreater(soft[29], .1)
        self.assertGreater(soft[28], soft[29])
        self.assertLess(soft[26], .9*hard[26])
        self.assertGreater(soft[22], .65*hard[22])
        # Normalize by the same unblocked disk, not by point brightness:
        # disk emission also changes the angular falloff.
        self.geom.write_text(self.geom.read_text().split('box Stop')[0])
        clear = row('clear', .45)
        for x, lo, hi in [(22, .99, 1.01), (26, .4, .95), (29, .01, .25), (31, 0, .001)]:
            visibility = soft[x] / clear[x]
            self.assertTrue(lo <= visibility <= hi, (x, visibility))

    def test_lamps(self):
        self.check_lamps()

    @unittest.skipUnless(os.getenv('BLOODFORGE_TEST_CUDA_UUID'), 'opt in with an idle GPU UUID')
    def test_cuda_lamps(self):
        self.gpu = os.environ['BLOODFORGE_TEST_CUDA_UUID']
        self.args.extend(['--backend', 'cuda', '--device', self.gpu])
        self.check_lamps()

    def check_lamps(self):
        # Receiver z=-4; from (2,0,0) the blocker at (1,0,-2) shadows
        # the centre, but camera rays to the centre miss the blocker.
        self.geom.write_text('box Wall 10 10 .2\nmove Wall 0 0 -4.1\ncolor Wall 1 1 1\n'
                             'box Stop .6 .6 .1\nmove Stop 1 0 -2\ncolor Stop 0 0 0\n')
        self.project.update(nodes=[self.project['nodes'][0], dict(name='Rig', translation=[2, 0, 0]),
                                   dict(name='Lamp', parent='Rig', light=dict(type='point')),
                                   dict(name='Moon', light=dict(type='directional', color=[0, 0, 1]))],
                            shots=[dict(id='one', camera='A', start=0, end=8)],
                            tracks=[dict(node='Lamp', path='light.intensity', interpolation='STEP',
                                         frames=[0, 2, dict(event='turn', offset=0)], values=[320, 640, 0]),
                                    dict(node='Lamp', path='light.color', interpolation='STEP',
                                         frames=[0, 2], values=[[1, .5, 0], [.25, 1, 0]]),
                                    dict(node='Moon', path='light.intensity', interpolation='STEP',
                                         frames=[0, 4], values=[8, 0])])
        self.scene.write_text(json.dumps(self.project))
        self.args.extend(['--time', '.125', '--end', '.625'])
        self.cli('-o', self.out)
        frames = [read_exr(p)[2] for p in sorted(self.out.glob('*.exr'))]
        self.assertEqual(len(frames), 4)
        a, b, moon, studio = [rgb[32*64+24] for rgb in frames]
        self.assertGreater(a[0]-moon[0], 2)
        self.assertAlmostEqual(b[0]-moon[0], .5*(a[0]-moon[0]), delta=.0001)
        self.assertAlmostEqual(b[1]-moon[1], 4*(a[1]-moon[1]), delta=.0001)
        self.assertGreater(moon[2]-studio[2], 2)
        self.assertEqual(moon[:2], studio[:2])
        self.assertEqual(frames[0][32*64+32], frames[2][32*64+32])
        missing = self.out / 'frame-000001.exr'
        original = missing.read_bytes()
        missing.unlink()
        before = self.fingerprints()
        self.project['tracks'][0]['values'][1] = 641
        self.scene.write_text(json.dumps(self.project))
        self.assertIn('job mismatch', self.cli('--resume', '-o', self.out, code=1).stderr)
        self.assertEqual(before, self.fingerprints())
        self.project['tracks'][0]['values'][1] = 640
        self.scene.write_text(json.dumps(self.project))
        self.cli('--resume', '-o', self.out)
        self.assertEqual(missing.read_bytes(), original)

    def test_rejections(self):
        self.refused('integer scene frames', '--time', '.1')
        self.refused('nonempty trim', '--end', '0')
        (self.root / 'map.png').touch()
        for update, reason in [({'materials': {'red': {'base_color': [1, 0, 0, .9]}}}, 'opaque'),
                               ({'textures': {'paint': 'map.png'}}, 'textures'),
                               ({'nodes': self.project['nodes'] + [dict(name='lamp', light={'type': 'spot'})]}, 'spot'),
                               ({'nodes': self.project['nodes'] + [dict(name='lamp', light={'type': 'point', 'range': 2})]}, 'range'),
                               ({'nodes': self.project['nodes'] + [dict(name=n, light={'type': 'directional'})
                                                                  for n in ['sun', 'moon']]}, 'at most one')]:
            self.scene.write_text(json.dumps({**self.project, **update}))
            self.refused(reason)
        del self.project['shots']
        self.scene.write_text(json.dumps(self.project))
        self.refused('shot list')
        self.scene.write_text('{')
        self.refused('invalid project JSON')

    def test_budget(self):
        # 125 * 50 * 50 * 100 * 32 = exactly one billion. The next
        # frame exceeds the limit even if only three samples would trace.
        self.project['duration'] = 126/8
        self.project['shots'][-1]['end'] = 126
        self.scene.write_text(json.dumps(self.project))
        for name, value in [('width', 50), ('height', 50), ('spp', 100), ('depth', 32)]:
            self.args[self.args.index('--'+name)+1] = str(value)
        self.refused('work limit exceeded')
        self.assertEqual(json.loads(self.cli('--end', str(125/8), '--probe').stdout)['frames'], 125)

    def fingerprints(self):
        return {p.name: (p.stat().st_ino, p.stat().st_mtime_ns, hashlib.sha256(p.read_bytes()).digest())
                for p in self.out.iterdir()}

    def test_resume_rejects_changed_tube_parameters(self):
        asset = self.root / 'trim.bf'
        source = 'torus Lip .148 .013 32 8\nhalf_torus Loop .107 .024 16 8\n'
        asset.write_text(source)
        self.project['geometry'] = [self.geom.name, asset.name]
        self.scene.write_text(json.dumps(self.project))
        self.cli('-o', self.out)
        keep = self.fingerprints()
        for param in ('.013', '.024'):
            asset.write_text(source.replace(param, '.016'))
            self.assertIn('job mismatch', self.cli('--resume', '-o', self.out, code=1).stderr)
            self.assertEqual(keep, self.fingerprints())
        asset.write_text(source)
        self.cli('--resume', '-o', self.out)
        self.assertEqual(keep, self.fingerprints())

    def test_resume_binds_every_shared_asset(self):
        second = self.root / 'cup.bf'
        second.write_text('cylinder Cup .2 .3 12\n')
        self.project['geometry'] = [self.geom.name, second.name]
        self.scene.write_text(json.dumps(self.project))
        self.cli('-o', self.out)
        files = sorted(self.out.glob('*.exr'))
        self.assertEqual(len(files), 8)
        keep = self.fingerprints()
        for asset in [self.geom, second]:
            before = asset.read_bytes()
            asset.write_bytes(before + b'# revised\n')
            self.assertIn('job mismatch', self.cli('--resume', '-o', self.out, code=1).stderr)
            self.assertEqual(keep, self.fingerprints())
            asset.write_bytes(before)
        self.cli('--resume', '-o', self.out)
        self.assertEqual(keep, self.fingerprints())

    def test_resume_identity_and_late_corruption(self):
        self.cli('-o', self.out)
        missing = self.out / 'frame-000000.exr'
        missing.unlink()
        before = self.fingerprints()
        for path, new in [(self.geom, self.geom.read_text()+'\n'),
                          (self.scene, json.dumps({**self.project, 'events': [dict(id='turn', frame=2)]})),
                          (self.scene, self.scene.read_text()+' ')]:
            original = path.read_bytes()
            path.write_text(new)
            self.assertIn('job mismatch', self.cli('--resume', '-o', self.out, code=1).stderr)
            self.assertEqual(self.fingerprints(), before)
            path.write_bytes(original)
        self.assertIn('job mismatch', self.cli('--resume', '--time', '.125', '-o', self.out, code=1).stderr)
        for flag in ('--spp', '--depth'):
            index = self.args.index(flag)+1
            original, self.args[index] = self.args[index], '3'
            self.assertIn('job mismatch', self.cli('--resume', '-o', self.out, code=1).stderr)
            self.args[index] = original
        self.assertEqual(self.fingerprints(), before)
        last = self.out / 'frame-000007.exr'
        last.write_bytes(last.read_bytes()[:-1])
        self.assertIn('invalid completed frame', self.cli('--resume', '-o', self.out, code=1).stderr)
        self.assertFalse(missing.exists())

    @unittest.skipUnless(hasattr(signal, 'SIGSTOP') and hasattr(os, 'WUNTRACED'), 'needs POSIX job control')
    def test_kill_and_resume(self):
        self.args[self.args.index('--spp')+1] = '64'
        with subprocess.Popen([*self.args, '--threads', '1', '-o', self.out], cwd=self.root,
                              env={'PATH': '/nonexistent'}, stdout=subprocess.PIPE) as p:
            try:
                deadline = time.monotonic()+15
                while not (self.out / 'frame-000000.exr').exists():
                    self.assertIsNone(p.poll())
                    self.assertLess(time.monotonic(), deadline)
                    time.sleep(.001)
                p.send_signal(signal.SIGSTOP)
                self.assertTrue(os.WIFSTOPPED(os.waitpid(p.pid, os.WUNTRACED)[1]))
                files = list(self.out.glob('*.exr'))
                self.assertTrue(0 < len(files) < 8)
                for path in files:
                    read_exr(path)
                before = self.fingerprints()
                self.assertIn('busy', self.cli('--resume', '-o', self.out, code=1).stderr)
                self.assertEqual(self.fingerprints(), before)
            finally:
                p.kill()
                p.wait(timeout=10)
            self.assertEqual(p.returncode, -signal.SIGKILL)
            self.assertEqual(p.stdout.read(), b'')
        self.cli('--resume', '--threads', '2', '-o', self.out)
        after = self.fingerprints()
        for path in [*files, self.out / 'job.txt']:
            self.assertEqual(after[path.name], before[path.name])
        full = self.root / 'full'
        self.cli('--threads', '1', '-o', full)
        for name in ['job.txt', *(f'frame-{i:06}.exr' for i in range(8))]:
            self.assertEqual((self.out / name).read_bytes(), (full / name).read_bytes())

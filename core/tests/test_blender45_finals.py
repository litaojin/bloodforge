"""Saved 4.5 camera pose, focal length and cuts in native linear EXRs."""
import json
import math
import os
from pathlib import Path
import signal
import struct
import subprocess as sp
import tempfile
import time
import unittest

from test_blend_finals import read_exr
from test_blend_inspect import BIN
from test_blender_lts import digest, run

AUTHOR = Path(__file__).with_name('fixtures') / 'author_blender45_finals.py'
VISIBILITY_AUTHOR = AUTHOR.with_name('author_blender45_visibility.py')
WINDOW = ('--time', str(1/24), '--end', str(6/24))


def distances(points, x, y):
    for (ax, ay), (bx, by) in zip(points, points[1:] + points[:1]):
        yield ((bx-ax)*(y-ay) - (by-ay)*(x-ax)) / math.hypot(bx-ax, by-ay)


class Blender45Finals(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        blender = os.environ.get('BLENDER45_LTS')
        if not blender:
            raise unittest.SkipTest('set BLENDER45_LTS to Blender 4.5.18')
        temp = tempfile.TemporaryDirectory(prefix='bloodforge-45-finals-')
        cls.addClassCleanup(temp.cleanup)
        cls.folder = Path(temp.name)
        env = {k: v for k, v in os.environ.items() if not k.startswith('BLENDER_USER_')}
        env.update(HOME=temp.name, LC_ALL='C', **{
            f'XDG_{key}_HOME': str(cls.folder / key.lower()) for key in ('CONFIG', 'CACHE', 'DATA')
        })
        cmd = (Path(blender).resolve(), '--background', '--factory-startup', '--disable-autoexec',
               '--threads', '2', '--python-exit-code', '71')
        run(*cmd, '--python', AUTHOR, '--', 'author', cls.folder, env=env)
        cls.oracle = {}
        for name in ('raw', 'zstd', 'translation', 'translation-zstd',
                     'far-limit', 'far-cut', 'position-cut', 'off-shot-shear',
                     'off-shot-zero', 'off-shot-zero-zstd', 'active-zero', 'active-zero-zstd'):
            src = cls.folder / f'{name}.blend'
            before = digest(src)
            path = src.with_suffix('.json')
            run(*cmd, src, '--python', AUTHOR, '--', 'reopen', path, env=env)
            cls.oracle[name] = json.loads(path.read_text())
            if digest(src) != before:
                raise AssertionError(f'Blender reopen changed {src.name}')
        cls.visibility = cls.folder / 'visibility'
        cls.visibility.mkdir()
        run(*cmd, '--python', VISIBILITY_AUTHOR, '--', 'author', cls.visibility, env=env)
        for encoding in ('raw', 'zstd'):
            src = cls.visibility / f'{encoding}.blend'
            before = digest(src)
            run(*cmd, src, '--python', VISIBILITY_AUTHOR, '--', 'reopen', cls.visibility, encoding, env=env)
            if digest(src) != before:
                raise AssertionError(f'Blender reopen changed {src.name}')

    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=self.folder, prefix='unrelated-')
        self.addCleanup(temp.cleanup)
        self.cwd = Path(temp.name)

    def source(self, name):
        return self.unchanged(self.folder / f'{name}.blend')

    def unchanged(self, src):
        before = digest(src)
        self.addCleanup(lambda: self.assertEqual(digest(src), before, f'{src.name} source changed'))
        return src

    def command(self, src, *options, spp=16, threads=2, window=WINDOW):
        return [BIN, 'stage', 'finals', src, *window, '--spp', str(spp), '--depth', '2',
                '--threads', str(threads), *options]

    def invoke(self, src, *options, **kwargs):
        return sp.run(self.command(src, *options, **kwargs), cwd=self.cwd, env={'PATH': '/nonexistent'},
                      capture_output=True, text=True, timeout=90)

    def test_linear_hdr_follows_independently_reopened_camera(self):
        decoded = {}
        for encoding in ('raw', 'zstd'):
            samples = self.oracle[encoding]
            with self.subTest(encoding=encoding):
                src = self.source(encoding)
                data = src.read_bytes()
                if encoding == 'zstd':
                    self.assertEqual(data[:4], b'\x28\xb5\x2f\xfd')
                    data = run('zstd', '-dc', src)
                self.assertEqual(data[:12], b'BLENDER-v405')
                self.assertEqual([s['frame'] for s in samples], list(range(11, 16)))
                self.assertEqual([s['camera'] for s in samples], ['Moving']*4 + ['Cut'])
                self.assertAlmostEqual(samples[0]['position'][0], -1.05, places=5)
                self.assertEqual(samples[1]['position'][0], .5)
                self.assertEqual(samples[1]['position'], samples[2]['position'])
                self.assertEqual(samples[2]['position'], samples[3]['position'])
                self.assertEqual([s['lens'] for s in samples[:4]], [38, 38, 57, 57])
                self.assertEqual([s['roll'] for s in samples[:3]], [0, 0, 0])
                self.assertAlmostEqual(samples[3]['roll'], .32)
                dst = self.cwd / encoding
                result = self.invoke(src, '-o', dst)
                self.assertEqual((result.returncode, result.stdout), (0, f'{dst}\n'), result.stderr)
                self.assertEqual(sorted(p.name for p in dst.glob('*.exr')),
                                 [f'frame-{i:06d}.exr' for i in range(5)])
                decoded[encoding] = [self.check_frame(dst / f'frame-{i:06d}.exr', i, s)
                                     for i, s in enumerate(samples)]
                self.assertTrue(all(a != b for a, b in zip(decoded[encoding], decoded[encoding][1:])))
        if len(decoded) == 2:
            self.assertEqual(decoded['raw'], decoded['zstd'])

    def test_direct_mesh_translation_hdr_projection_and_occlusion(self):
        decoded = {}
        for encoding in ('translation', 'translation-zstd'):
            with self.subTest(encoding=encoding):
                src = self.source(encoding)
                if encoding.endswith('zstd'):
                    self.assertEqual(src.read_bytes()[:4], b'\x28\xb5\x2f\xfd')
                    self.assertEqual(run('zstd', '-dc', src)[:12], b'BLENDER-v405')
                else:
                    self.assertEqual(src.read_bytes()[:12], b'BLENDER-v405')
                samples = self.oracle[encoding]
                self.assertEqual([s['camera'] for s in samples], ['Moving']*4 + ['Cut'])
                for sample, x in zip(samples, (-.60, .30, .125, -.50, -1.20), strict=True):
                    self.assertAlmostEqual(sample['marker'][0], x, places=5)
                    self.assertAlmostEqual(sample['marker'][1], .24, places=5)
                dst = self.cwd / encoding
                p = self.invoke(src, '-o', dst)
                self.assertEqual((p.returncode, p.stdout), (0, f'{dst}\n'), p.stderr)
                decoded[encoding] = [self.check_frame(dst / f'frame-{i:06d}.exr', i, s)
                                     for i, s in enumerate(samples)]
        if len(decoded) == 2:
            self.assertEqual(decoded['translation'], decoded['translation-zstd'])

    def test_large_coordinate_motion_matches_reopened_blender_bakes(self):
        blender = Path(os.environ['BLENDER45_LTS']).resolve()
        author = AUTHOR.with_name('author_blender45_finals_precision.py')
        cmd = (blender, '--background', '--factory-startup', '--disable-autoexec',
               '--threads', '2', '--python-exit-code', '71')
        env = {k: v for k, v in os.environ.items() if not k.startswith('BLENDER_USER_')}
        env.update(HOME=str(self.cwd), LC_ALL='C', **{
            f'XDG_{key}_HOME': str(self.cwd / key.lower()) for key in ('CONFIG', 'CACHE', 'DATA')
        })
        run(*cmd, '--python', author, '--', 'author', self.cwd, env=env)

        def render(src, dst):
            p = self.invoke(src, '-o', dst, spp=4, window=())
            self.assertEqual((p.returncode, p.stdout), (0, f'{dst}\n'), p.stderr)
            return dst

        def decode(path, frame, index):
            w, h, rgb, tags = read_exr(path)
            self.assertEqual((w, h), (256, 160))
            self.assertEqual(tags['bfSavedFrame'], ('int', struct.pack('<i', frame)))
            self.assertEqual(tags['bfClipIndex'], ('int', struct.pack('<i', index)))
            raw = run('ffmpeg', '-v', 'error', '-xerror', '-i', path, '-frames:v', '1',
                      '-pix_fmt', 'gbrpf32le', '-c:v', 'rawvideo', '-threads', '1', '-f', 'rawvideo', '-')
            n = w*h
            self.assertEqual(len(raw), 12*n)
            g, b, r = (struct.unpack_from(f'<{n}f', raw, c*n*4) for c in range(3))
            self.assertEqual(list(zip(r, g, b)), rgb)
            return rgb

        for kind in ('moving', 'both'):
            for encoding in ('raw', 'zstd'):
                with self.subTest(kind=kind, encoding=encoding):
                    name = f'{kind}-{encoding}'
                    src = self.unchanged(self.cwd / f'{name}.blend')
                    data = src.read_bytes()
                    if encoding == 'zstd':
                        self.assertEqual(data[:4], b'\x28\xb5\x2f\xfd')
                        data = run('zstd', '-dc', src)
                    self.assertEqual(data[:12], b'BLENDER-v405')
                    run(*cmd, src, '--python', author, '--', 'bake', self.cwd, name, env=env)
                    moving = render(src, self.cwd / f'{name}-job')
                    differences = []
                    for i, frame in enumerate((10, 11, 12)):
                        baked_src = self.unchanged(self.cwd / f'{name}-baked-{frame}.blend')
                        baked = render(baked_src, self.cwd / f'{name}-baked-job-{frame}')
                        expected = decode(baked / 'frame-000000.exr', frame, 0)
                        self.assertGreater(expected.count((4., 0., 0.)), 1000)
                        actual = decode(moving / f'frame-{i:06d}.exr', frame, i)
                        differences.append(sum(a != b for a, b in zip(actual, expected, strict=True)))
                    self.assertEqual(differences, [0, 0, 0], 'decoded RGB differences at saved frames 10, 11, 12')
                    rev = 'visibility-2' if kind == 'both' else 'location-2'
                    self.assertIn(f'renderer=cpu-bvh-45-{rev}\n', (moving / 'job.txt').read_text())

    def check_frame(self, path, i, sample):
        w, h, rgb, tags = read_exr(path)
        self.assertEqual((w, h), (160, 96))
        self.assertEqual(tags['bfClipIndex'], ('int', struct.pack('<i', i)))
        self.assertEqual(tags['bfSavedFrame'], ('int', struct.pack('<i', sample['frame'])))
        raw = run('ffmpeg', '-v', 'error', '-xerror', '-i', path, '-frames:v', '1',
                  '-pix_fmt', 'gbrpf32le', '-c:v', 'rawvideo', '-threads', '1', '-f', 'rawvideo', '-')
        n = w*h
        self.assertEqual(len(raw), 12*n)
        g, b, r = (struct.unpack_from(f'<{n}f', raw, c*n*4) for c in range(3))
        self.assertEqual(list(zip(r, g, b)), rgb)
        interior = exterior = overlap = 0
        for y in range(h):
            for x in range(w):
                d = max(distances(sample['points'], x+.5, y+.5))
                front = max(distances(sample['foreground'], x+.5, y+.5)) if 'foreground' in sample else math.inf
                # Exclude only the subpixel jitter band of the projected triangle.
                expected = ((0., 0., 4.) if front < -1 else
                            None if front <= 1 else
                            (3., 1.) if d < -1 and 'foreground' in sample else
                            (3., 1., .5) if d < -1 else (0., 0., 0.) if d > 1 else None)
                if expected is not None and rgb[y*w+x][:len(expected)] != expected:
                    self.fail(f'saved frame {sample["frame"]}, pixel {(x, y)}: '
                              f'{rgb[y*w+x]} != {expected}; projection {sample["points"]}')
                interior += d < -1 and front > 1
                exterior += d > 1 and front > 1
                overlap += d < -1 and front < -1
        self.assertGreater(interior, 40 if 'foreground' in sample else 100)
        self.assertGreater(exterior, 100)
        if 'foreground' in sample and sample['frame'] in (12, 13, 14):
            self.assertGreater(overlap, 40)
        return raw

    def test_static_mesh_admission_does_not_inherit_legacy_preview_features(self):
        for name, diagnostic in (
                ('excluded-visibility', 'animated meshes must be render-visible'),
                ('rotation', 'only location keys'),
                ('parented-translation', 'static meshes must be unparented'),
                ('modified-translation', 'static meshes must be unparented'),
                ('modifier', 'static meshes must be unparented and have no modifiers'),
                ('shape', 'static mesh data cannot have animation or shape keys')):
            with self.subTest(name=name):
                src = self.source(name)
                dst = self.cwd / name
                for options in (('--probe',), ('-o', dst)):
                    p = self.invoke(src, *options)
                    self.assertEqual((p.returncode, p.stdout), (1, ''), p.stderr)
                    self.assertIn(diagnostic, p.stderr)
                    self.assertEqual(list(self.cwd.iterdir()), [])

    def test_sheared_camera_is_refused_before_any_publication(self):
        src = self.source('shear-camera')
        for options in (('--probe',), ('-o', self.cwd / 'shear')):
            p = self.invoke(src, *options)
            self.assertEqual((p.returncode, p.stdout), (1, ''), p.stderr)
            self.assertIn('sheared camera transform', p.stderr)
            self.assertEqual(list(self.cwd.iterdir()), [])

    def test_numeric_limits_cover_the_interior_cut_before_publication(self):
        trim = ('--time', str(2/24), '--end', str(3/24))
        after = ('--time', str(3/24), '--end', str(6/24))
        for kind in ('far-cut', 'position-cut'):
            src = self.source(kind)
            samples = self.oracle[kind]
            self.assertEqual([s['camera'] for s in samples], ['Moving', 'Cut', 'Moving', 'Moving', 'Moving'])
            if kind == 'far-cut':
                self.assertEqual(samples[1]['far'], 10000000876544)
            else:
                self.assertGreater(samples[1]['position'][0], 1e13)
            p = self.invoke(src, '--probe', window=after, spp=1)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertEqual([row['saved_frame'] for row in json.loads(p.stdout)['probes']], [13, 14, 15])
            for label, options, window in (
                    ('single-probe', ('--probe',), trim),
                    ('full-probe', ('--probe',), WINDOW),
                    ('publish', ('-o', self.cwd / kind), WINDOW)):
                with self.subTest(kind=kind, operation=label):
                    p = self.invoke(src, *options, window=window, spp=1)
                    self.assertEqual((p.returncode, p.stdout), (1, ''), p.stderr)
                    self.assertIn('numeric/memory limits', p.stderr)
                    self.assertFalse((self.cwd / kind).exists())

    def test_bad_interior_camera_refuses_before_touching_resume_directory(self):
        dst = self.cwd / 'resume'
        dst.mkdir()
        job = dst / 'job.txt'
        job.write_bytes(b'Not a checkpoint; camera admission must run first.\n')
        before = job.stat()
        p = self.invoke(self.source('far-cut'), '--resume', '-o', dst, spp=1)
        self.assertEqual((p.returncode, p.stdout), (1, ''), p.stderr)
        self.assertIn('numeric/memory limits', p.stderr)
        self.assertEqual(list(dst.iterdir()), [job])
        self.assertEqual(job.stat(), before, 'checkpoint was read or modified')

    def test_closest_saved_far_plane_below_limit_is_renderable(self):
        src = self.source('far-limit')
        self.assertEqual(self.oracle['far-limit'][1]['far'], 9999999827968)
        p = self.invoke(src, '--probe', spp=1)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual([row['saved_frame'] for row in json.loads(p.stdout)['probes']], [11, 13, 15])
        self.assertEqual(list(self.cwd.iterdir()), [])
        dst = self.cwd / 'valid'
        p = self.invoke(src, '-o', dst, spp=1)
        self.assertEqual((p.returncode, p.stdout), (0, f'{dst}\n'), p.stderr)
        _, _, pixels, tags = read_exr(dst / 'frame-000001.exr')
        self.assertEqual(tags['bfSavedFrame'], ('int', struct.pack('<i', 12)))
        self.assertIn((0., 0., 4.), pixels)

    def test_inactive_sheared_pose_does_not_invalidate_active_shots(self):
        src = self.source('off-shot-shear')
        samples = self.oracle['off-shot-shear']
        self.assertEqual([s['camera'] for s in samples], ['Moving']*4 + ['Cut'])
        self.assertTrue(all(abs(s['moving_shear']) <= 1e-6 for s in samples[:4]))
        self.assertGreater(abs(samples[4]['moving_shear']), .1)

        def render(tag, window):
            dst = self.cwd / tag
            p = self.invoke(src, '-o', dst, window=window, spp=1)
            self.assertEqual((p.returncode, p.stdout), (0, f'{dst}\n'), p.stderr)
            return [read_exr(path)[2] for path in sorted(dst.glob('*.exr'))]

        before = render('before', ('--time', str(1/24), '--end', str(5/24)))
        after = render('after', ('--time', str(5/24), '--end', str(6/24)))
        self.assertEqual((len(before), len(after)), (4, 1))
        p = self.invoke(src, '--probe', spp=1)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual([row['saved_frame'] for row in json.loads(p.stdout)['probes']], [11, 13, 15])
        self.assertEqual(render('combined', WINDOW), before + after)

    def test_inactive_zero_scale_at_the_cut_matches_valid_control(self):
        for suffix in ('', '-zstd'):
            with self.subTest(encoding=suffix or 'raw'):
                name = f'off-shot-zero{suffix}'
                src = self.source(name)
                self.assertEqual(src.read_bytes()[:4], b'\x28\xb5\x2f\xfd' if suffix else b'BLEN')
                samples = self.oracle[name]
                self.assertEqual([s['camera'] for s in samples], ['Moving']*4 + ['Cut'])
                self.assertEqual([s['moving_determinant'] == 0 for s in samples], [False]*4 + [True])
                self.assertTrue(all(s['active_determinant'] > .99 for s in samples))
                p = self.invoke(src, '--probe', spp=4)
                self.assertEqual(p.returncode, 0, p.stderr)
                self.assertEqual([row['saved_frame'] for row in json.loads(p.stdout)['probes']], [11, 13, 15])

                dst, control = self.cwd / name, self.cwd / f'control{suffix}'
                for source, output in ((src, dst), (self.source(f'translation{suffix}'), control)):
                    p = self.invoke(source, '-o', output, spp=4)
                    self.assertEqual((p.returncode, p.stdout), (0, f'{output}\n'), p.stderr)
                expected = [f'frame-{i:06d}.exr' for i in range(5)]
                for output in (dst, control):
                    self.assertEqual(sorted(p.name for p in output.glob('*.exr')), expected)
                for name in expected:
                    actual = read_exr(dst / name)
                    reference = read_exr(control / name)
                    # Different saves intentionally have distinct checkpoint IDs.
                    self.assertNotEqual(actual[3].pop('bfJob'), reference[3].pop('bfJob'))
                    self.assertEqual(actual, reference)

    def test_active_zero_scale_between_probe_frames_refuses_before_output(self):
        for suffix in ('', '-zstd'):
            with self.subTest(encoding=suffix or 'raw'):
                name = f'active-zero{suffix}'
                src = self.source(name)
                self.assertEqual(src.read_bytes()[:4], b'\x28\xb5\x2f\xfd' if suffix else b'BLEN')
                samples = self.oracle[name]
                self.assertEqual([s['camera'] for s in samples], ['Moving']*4 + ['Cut'])
                self.assertEqual([s['active_determinant'] == 0 for s in samples], [False, True, False, False, False])
                dst = self.cwd / name
                for args in (('--probe',), ('-o', dst)):
                    p = self.invoke(src, *args, spp=4)
                    self.assertEqual((p.returncode, p.stdout), (1, ''), p.stderr)
                    self.assertIn('cannot normalize a zero or non-finite vector', p.stderr)
                    self.assertEqual(list(self.cwd.iterdir()), [])
                dst.mkdir()
                try:
                    p = self.invoke(src, '--resume', '-o', dst, spp=4)
                    self.assertEqual((p.returncode, p.stdout), (1, ''), p.stderr)
                    self.assertIn('cannot normalize a zero or non-finite vector', p.stderr)
                    self.assertEqual(list(dst.iterdir()), [])
                finally:
                    dst.rmdir()

    @unittest.skipUnless(hasattr(signal, 'SIGSTOP'), 'requires process job-control signals')
    def test_real_interruption_and_resume_match_uninterrupted_bytes(self):
        self.interrupt_and_resume(self.source('translation-zstd'))

    @unittest.skipUnless(hasattr(signal, 'SIGSTOP'), 'requires process job-control signals')
    def test_visibility_interruption_and_resume_match_uninterrupted_bytes(self):
        self.interrupt_and_resume(self.unchanged(self.visibility / 'zstd.blend'))

    def interrupt_and_resume(self, src):
        dst, full = self.cwd / 'resumed', self.cwd / 'full'
        size = ('--width', '480', '--height', '288')

        def stamp(p):
            stat = p.stat()
            return stat.st_ino, stat.st_mtime_ns, digest(p)

        probe = self.invoke(src, '--probe')
        self.assertEqual(probe.returncode, 0, probe.stderr)
        report = json.loads(probe.stdout)
        self.assertEqual((report['frames'], [p['saved_frame'] for p in report['probes']]), (5, [11, 13, 15]))
        self.assertEqual(list(self.cwd.iterdir()), [])
        child = sp.Popen(self.command(src, *size, '-o', dst, spp=96, threads=1), cwd=self.cwd,
                         env={'PATH': '/nonexistent'}, stdout=sp.PIPE, stderr=sp.PIPE, text=True)
        try:
            deadline = time.monotonic() + 60
            while not (dst / 'frame-000000.exr').is_file():
                self.assertIsNone(child.poll(), 'renderer exited before first completed frame')
                self.assertLess(time.monotonic(), deadline)
                time.sleep(.002)
            child.send_signal(signal.SIGSTOP)
            _, status = os.waitpid(child.pid, os.WUNTRACED)
            self.assertTrue(os.WIFSTOPPED(status))
            retained = sorted(dst.glob('*.exr'))
            self.assertTrue(0 < len(retained) < 5, retained)
            before = {p: stamp(p) for p in [dst / 'job.txt', *retained]}
            busy = self.invoke(src, *size, '--resume', '-o', dst, spp=96)
            self.assertEqual((busy.returncode, busy.stdout), (1, ''), busy.stderr)
            self.assertIn('job directory is busy', busy.stderr)
            self.assertEqual({p: stamp(p) for p in before}, before)
        finally:
            if child.poll() is None:
                child.kill()
            stdout, stderr = child.communicate(timeout=10)
        self.assertEqual((child.returncode, stdout), (-signal.SIGKILL, ''), stderr)
        for output, args in ((dst, ('--resume',)), (full, ())):
            result = self.invoke(src, *size, *args, '-o', output, spp=96)
            self.assertEqual((result.returncode, result.stdout), (0, f'{output}\n'), result.stderr)
        self.assertEqual({p: stamp(p) for p in before}, before)
        for name in ['job.txt', *[f'frame-{i:06d}.exr' for i in range(5)]]:
            self.assertTrue((dst / name).read_bytes() == (full / name).read_bytes(), name)

    def test_visibility_matches_blender_baked_primary_shadow_and_bounce(self):
        def decode(path):
            w, h, rgb, tags = read_exr(path)
            self.assertEqual((w, h), (160, 96))
            raw = run('ffmpeg', '-v', 'error', '-xerror', '-i', path, '-frames:v', '1',
                      '-pix_fmt', 'gbrpf32le', '-c:v', 'rawvideo', '-threads', '1', '-f', 'rawvideo', '-')
            self.assertEqual(len(raw), 12*w*h)
            g, b, r = (struct.unpack_from(f'<{w*h}f', raw, c*w*h*4) for c in range(3))
            self.assertEqual(list(zip(r, g, b)), rgb)
            return (raw, rgb, tags['bfSavedFrame'])

        rows = json.loads((self.visibility / 'raw.json').read_text())
        self.assertEqual(rows, json.loads((self.visibility / 'zstd.json').read_text()))
        self.assertEqual([(s['cut'], s['caster'], s['marker']) for s in rows],
                         [('A', False, True), ('A', True, False), ('A', False, True),
                          ('A', False, True), ('B', True, False)])
        self.assertNotEqual(rows[1]['x'], rows[-1]['x'])
        completed = []
        for encoding in ('raw', 'zstd'):
            with self.subTest(encoding=encoding):
                src = self.unchanged(self.visibility / f'{encoding}.blend')
                data = src.read_bytes()
                if encoding == 'zstd':
                    self.assertEqual(data[:4], b'\x28\xb5\x2f\xfd')
                    data = run('zstd', '-dc', src)
                self.assertEqual(data[:12], b'BLENDER-v405')
                dst = self.cwd / encoding
                p = self.invoke(src, '-o', dst, spp=64)
                self.assertEqual((p.returncode, p.stdout), (0, f'{dst}\n'), p.stderr)
                self.assertIn('renderer=cpu-bvh-45-visibility-1\n', (dst / 'job.txt').read_text())
                self.assertEqual(len(list(dst.glob('*.exr'))), len(rows))
                completed.append(encoding)
        if not completed:
            return  # Both encodings already reported their failures via subTest.
        for i, row in enumerate(rows):
            saved = row['frame']
            src = self.unchanged(self.visibility / f'baked-{saved}.blend')
            dst = self.cwd / f'baked-{saved}'
            p = sp.run([BIN, 'stage', 'finals', src, '--time', str((i+1)/24), '--end', str((i+2)/24),
                        '--spp', '64', '--depth', '2', '--threads', '2', '-o', dst],
                       cwd=self.cwd, env={'PATH': '/nonexistent'}, capture_output=True, text=True, timeout=90)
            self.assertEqual((p.returncode, p.stdout), (0, f'{dst}\n'), p.stderr)
            static = decode(dst / 'frame-000000.exr')
            for encoding in completed:
                actual = decode(self.cwd / encoding / f'frame-{i:06d}.exr')
                self.assertEqual(actual[2], ('int', struct.pack('<i', saved)))
                self.assertTrue(actual[0] == static[0], f'{encoding} saved frame {saved} differed from baked rays')
            def at(key):
                x, y = row[key]
                return static[1][y*160+x]
            if row['caster']:
                self.assertEqual(at('primary')[1], 4.)
                self.assertEqual(at('shadow')[0], 0.)
                self.assertGreater(at('bounce')[1], 0.)
                self.assertEqual(at('blue')[2], 0.)
            else:
                self.assertEqual(at('primary')[1], 0.)
                self.assertGreater(at('shadow')[0], .01)
                self.assertEqual(at('bounce')[1], 0.)
                self.assertEqual(at('blue')[2], 4.)

    def test_visibility_rejects_nonconstant_or_nonboolean_keys(self):
        for name in ('nonconstant', 'nonboolean'):
            with self.subTest(name=name):
                src = self.unchanged(self.visibility / f'{name}.blend')
                for args in (('--probe',), ('-o', self.cwd / name)):
                    p = self.invoke(src, *args)
                    self.assertEqual((p.returncode, p.stdout), (1, ''), p.stderr)
                    self.assertIn('hide_render needs constant boolean keys', p.stderr)
                    self.assertEqual(list(self.cwd.iterdir()), [])
